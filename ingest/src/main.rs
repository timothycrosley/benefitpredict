//! benefitpredict-ingest: High-speed streaming Transparency in Coverage (TiC) MRF-to-Parquet ingestor.
//!
//! Streams .json, .json.gz, and .json.zip MRF files in batches, plus a set of declared group IDs
//! regardless of whether `provider_references` appears before or after `in_network`,
//! emitting 3 Zstd-compressed Parquet tables:
//!   - providers.parquet      (provider_group_id, business_name, tin, npi, tin_type)
//!   - rates.parquet          (rate_group_id, billing_code, billing_code_type, billing_class,
//!                             negotiated_type, negotiated_rate, modifiers,
//!                             setting, negotiation_arrangement, expiration_date, service_codes)
//!   - rate_providers.parquet (rate_group_id, provider_group_id)

mod standard;

use anyhow::{Context, Result};
use arrow::array::{Float64Builder, Int64Builder, StringBuilder};
use arrow::datatypes::{DataType, Field, Schema};
use arrow::record_batch::RecordBatch;
use clap::Parser;
use flate2::read::MultiGzDecoder;
use parquet::arrow::ArrowWriter;
use parquet::basic::{Compression, ZstdLevel};
use parquet::file::properties::WriterProperties;
use serde::de::{self, Deserializer, IgnoredAny, MapAccess, SeqAccess, Visitor};
use serde::Deserialize;
use std::fmt;
use std::fs::{self, File};
use std::io::{BufReader, Read};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Instant;
use zip::ZipArchive;

const BATCH_SIZE: usize = 65_536;

#[derive(Parser, Debug)]
#[command(name = "benefitpredict-ingest", about = "Stream TiC MRF JSON/GZ/ZIP into Zstd Parquet tables")]
struct Args {
    /// Validate a single standard document before normalization.
    #[arg(long)]
    standard: bool,

    /// Path to input .json, .json.gz, or .json.zip MRF file
    #[arg(short, long)]
    input: PathBuf,

    /// Output directory for Parquet tables (providers.parquet, rates.parquet, rate_providers.parquet)
    #[arg(short, long)]
    out_dir: PathBuf,

    /// Restrict fee-for-service ingestion to a local NPI list (one ID per line).
    /// External references must precede prices when this option is used.
    #[arg(long)]
    npi_list: Option<PathBuf>,

    /// Optional comma-separated billing codes to keep (omit to ingest ALL codes)
    #[arg(long)]
    codes: Option<String>,

    /// Reject any provider reference outside this single named network.
    #[arg(long)]
    expected_network: Option<String>,

    /// Retain only provider references explicitly listing the expected network.
    #[arg(long, requires = "expected_network")]
    filter_network: bool,

    /// Require explicit outpatient eligibility for institutional price comparisons.
    #[arg(long)]
    outpatient_only: bool,

    /// Also include unqualified inpatient MS-DRG prices, never inpatient CPT.
    #[arg(long, requires = "outpatient_only")]
    include_inpatient_drg: bool,

    /// Private review only. Include every setting for selected codes, even
    /// unlinked prices. Append review_terms_json with source coordinates,
    /// setting, code version and conditions. Read declarations twice and
    /// isolate bad groups in reference_holds.jsonl. Never use as a release table.
    #[arg(long, conflicts_with_all = ["outpatient_only", "npi_list", "filter_network", "standard"])]
    review_terms: bool,
}

/// Published references are nonnegative integers. Reserve negative values
/// exclusively for synthetic inline groups. Never round a float, wrap a
/// large integer or alias an invalid string to group zero.
#[derive(Debug, Clone)]
struct FlexId(i64);

impl<'de> Deserialize<'de> for FlexId {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> std::result::Result<Self, D::Error> {
        struct FlexIdVisitor;
        impl<'de> Visitor<'de> for FlexIdVisitor {
            type Value = FlexId;
            fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
                f.write_str("a nonnegative integer provider reference or canonical decimal string")
            }
            fn visit_i64<E: de::Error>(self, v: i64) -> std::result::Result<FlexId, E> {
                if v < 0 {
                    return Err(E::custom("negative provider reference"));
                }
                Ok(FlexId(v))
            }
            fn visit_u64<E: de::Error>(self, v: u64) -> std::result::Result<FlexId, E> {
                i64::try_from(v)
                    .map(FlexId)
                    .map_err(|_| E::custom("provider reference overflow"))
            }
            fn visit_str<E: de::Error>(self, v: &str) -> std::result::Result<FlexId, E> {
                if !(1..=19).contains(&v.len())
                    || (v.starts_with('0') && v.len() != 1)
                    || !v.bytes().all(|c| c.is_ascii_digit())
                {
                    return Err(E::custom("invalid provider reference"));
                }
                v.parse::<i64>()
                    .map(FlexId)
                    .map_err(|_| E::custom("provider reference overflow"))
            }
        }
        deserializer.deserialize_any(FlexIdVisitor)
    }
}

#[derive(Default)]
struct PublishedGroups(std::collections::HashSet<i64>);

impl PublishedGroups {
    fn declare(&mut self, id: &FlexId) -> Result<()> {
        anyhow::ensure!(
            self.0.insert(id.0),
            "duplicate provider_group_id {}",
            id.0
        );
        Ok(())
    }
}

/// Flexible string deserializer (handles string, integer, or null).
#[derive(Debug, Clone, Default)]
struct FlexStr(String);

impl<'de> Deserialize<'de> for FlexStr {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> std::result::Result<Self, D::Error> {
        struct FlexStrVisitor;
        impl<'de> Visitor<'de> for FlexStrVisitor {
            type Value = FlexStr;
            fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
                f.write_str("a string, number, or null")
            }
            fn visit_str<E>(self, v: &str) -> std::result::Result<FlexStr, E> {
                Ok(FlexStr(v.to_string()))
            }
            fn visit_string<E>(self, v: String) -> std::result::Result<FlexStr, E> {
                Ok(FlexStr(v))
            }
            fn visit_i64<E>(self, v: i64) -> std::result::Result<FlexStr, E> {
                Ok(FlexStr(v.to_string()))
            }
            fn visit_u64<E>(self, v: u64) -> std::result::Result<FlexStr, E> {
                Ok(FlexStr(v.to_string()))
            }
            fn visit_unit<E>(self) -> std::result::Result<FlexStr, E> {
                Ok(FlexStr(String::new()))
            }
            fn visit_none<E>(self) -> std::result::Result<FlexStr, E> {
                Ok(FlexStr(String::new()))
            }
        }
        deserializer.deserialize_any(FlexStrVisitor)
    }
}

/// Treat an explicit JSON `null` the same as a missing field.
fn null_default<'de, D, T>(d: D) -> std::result::Result<T, D::Error>
where
    D: Deserializer<'de>,
    T: Default + Deserialize<'de>,
{
    Ok(Option::<T>::deserialize(d)?.unwrap_or_default())
}

#[derive(Deserialize)]
struct TinInfo {
    #[serde(default, rename = "type")]
    kind: FlexStr,
    #[serde(default)]
    value: FlexStr,
    #[serde(default)]
    business_name: FlexStr,
}

#[derive(Deserialize)]
struct ProviderGroup {
    #[serde(default)]
    npi: Vec<FlexStr>,
    #[serde(default)]
    tin: Option<TinInfo>,
}

#[derive(Deserialize)]
struct ProviderReference {
    #[serde(default)]
    network_name: serde_json::Value,
    provider_group_id: FlexId,
    #[serde(default)]
    provider_groups: Vec<ProviderGroup>,
}

/// Do not collapse explicit null into an absent property in private reviews.
fn present<'de, D: Deserializer<'de>>(
    d: D,
) -> std::result::Result<Option<serde_json::Value>, D::Error> {
    serde_json::Value::deserialize(d).map(Some)
}

#[derive(serde::Serialize)]
struct ReviewTerms<'a> {
    // Zero-based paths in the unfiltered source, not the generated group ID.
    item_index: usize,
    rate_index: usize,
    price_index: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    setting: Option<&'a serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    additional_information: Option<&'a serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    billing_code_type_version: Option<&'a serde_json::Value>,
}

#[derive(Deserialize)]
struct NegotiatedPrice {
    #[serde(default, deserialize_with = "present")]
    setting: Option<serde_json::Value>,
    #[serde(default)]
    expiration_date: FlexStr,
    #[serde(default, deserialize_with = "present")]
    additional_information: Option<serde_json::Value>,
    #[serde(default, deserialize_with = "null_default")]
    negotiated_rate: f64,
    #[serde(default)]
    negotiated_type: FlexStr,
    #[serde(default)]
    billing_class: FlexStr,
    #[serde(default, deserialize_with = "null_default")]
    billing_code_modifier: Vec<FlexStr>,
    #[serde(default, deserialize_with = "null_default")]
    service_code: Vec<FlexStr>,
}

#[derive(Deserialize)]
#[serde(bound(deserialize = "Id: Deserialize<'de>"))]
struct NegotiatedRateBlock<Id = FlexId> {
    #[serde(default, deserialize_with = "null_default")]
    provider_references: Vec<Id>,
    /// TiC v1.0 files (e.g. CHPW) list providers inline instead of by reference.
    #[serde(default, deserialize_with = "null_default")]
    provider_groups: Vec<ProviderGroup>,
    // Some v1.1 feeds, including CDPHP, use the singular key for this array.
    #[serde(default, alias = "negotiated_price")]
    negotiated_prices: Vec<NegotiatedPrice>,
}

#[derive(Deserialize)]
#[serde(bound(deserialize = "Id: Deserialize<'de>"))]
struct InNetworkItem<Id = FlexId> {
    #[serde(default)]
    negotiation_arrangement: FlexStr,
    #[serde(default)]
    billing_code: FlexStr,
    #[serde(default)]
    billing_code_type: FlexStr,
    #[serde(default, deserialize_with = "present")]
    billing_code_type_version: Option<serde_json::Value>,
    #[serde(default)]
    negotiated_rates: Vec<NegotiatedRateBlock<Id>>,
}

// In private review mode, inspect just the declaration IDs on a first pass.
// This also catches duplicates declared *after* prices that use the ID.
// Normal ingestion stays single-pass and rejects malformed input outright.
#[derive(Deserialize)]
struct Declaration {
    #[serde(default, deserialize_with = "present")]
    provider_group_id: Option<serde_json::Value>,
}

#[derive(Deserialize)]
struct DeclarationList {
    #[serde(default)]
    provider_references: Vec<Declaration>,
}

struct ReferenceReview<W> {
    declarations: Vec<Option<i64>>,
    unique: std::collections::HashSet<i64>,
    duplicates: std::collections::HashSet<i64>,
    held_declarations: usize,
    held_blocks: usize,
    log: W,
}

impl<W: std::io::Write> ReferenceReview<W> {
    fn scan(input: impl Read, mut log: W) -> Result<Self> {
        let raw: DeclarationList = serde_json::from_reader(BufReader::new(input))?;
        let mut unique = std::collections::HashSet::new();
        let mut duplicates = std::collections::HashSet::new();
        let mut declarations = Vec::with_capacity(raw.provider_references.len());
        for entry in &raw.provider_references {
            let id = entry.provider_group_id.as_ref()
                .and_then(|v| FlexId::deserialize(v).ok())
                .map(|v| v.0);
            if let Some(n) = id {
                if !unique.insert(n) {
                    duplicates.insert(n);
                }
            }
            declarations.push(id);
        }
        unique.retain(|id| !duplicates.contains(id));
        let mut held_declarations = 0;
        for (index, entry) in raw.provider_references.into_iter().enumerate() {
            let reason = match declarations[index] {
                Some(id) if unique.contains(&id) => continue,
                Some(_) => "duplicate declaration",
                None if entry.provider_group_id.is_none() => "missing ID",
                None => "invalid ID",
            };
            declarations[index] = None;
            held_declarations += 1;
            writeln!(log, "{}", serde_json::json!({
                "declaration_index": index,
                "raw_id": entry.provider_group_id,
                "reason": reason
            }))?;
        }
        Ok(Self {
            declarations,
            unique,
            duplicates,
            held_declarations,
            held_blocks: 0,
            log,
        })
    }

    fn item(&mut self, item: InNetworkItem<serde_json::Value>, index: usize) -> Result<InNetworkItem> {
        let mut rates = Vec::with_capacity(item.negotiated_rates.len());
        for (rate_index, rate) in item.negotiated_rates.into_iter().enumerate() {
            let mut ids = Vec::with_capacity(rate.provider_references.len());
            let mut issues = Vec::new();
            for (position, token) in rate.provider_references.iter().enumerate() {
                let reason = match FlexId::deserialize(token) {
                    Ok(id) if self.unique.contains(&id.0) => {
                        ids.push(id);
                        continue;
                    }
                    Ok(id) if self.duplicates.contains(&id.0) => "duplicate declaration",
                    Ok(_) => "missing declaration",
                    Err(_) => "invalid ID",
                };
                issues.push(serde_json::json!({"position":position,"reason":reason}));
            }
            let mut inline = rate.provider_groups;
            if !issues.is_empty() {
                // Never present a partial roster as complete. Keep all price
                // terms unlinked, with a pointer to the original block.
                ids.clear();
                inline.clear();
                self.held_blocks += 1;
                writeln!(self.log, "{}", serde_json::json!({
                    "item_index":index, "rate_index":rate_index,
                    "raw_references":rate.provider_references, "issues":issues
                }))?;
            }
            rates.push(NegotiatedRateBlock {
                provider_references: ids,
                provider_groups: inline,
                negotiated_prices: rate.negotiated_prices,
            });
        }
        Ok(InNetworkItem {
            negotiation_arrangement: item.negotiation_arrangement,
            billing_code: item.billing_code,
            billing_code_type: item.billing_code_type,
            billing_code_type_version: item.billing_code_type_version,
            negotiated_rates: rates,
        })
    }
}

fn zstd_props() -> WriterProperties {
    WriterProperties::builder()
        .set_compression(Compression::ZSTD(ZstdLevel::try_new(3).unwrap()))
        .build()
}

struct ProviderWriter {
    writer: ArrowWriter<File>,
    schema: Arc<Schema>,
    pg_ids: Int64Builder,
    bnames: StringBuilder,
    tins: StringBuilder,
    tin_types: StringBuilder,
    npis: StringBuilder,
    count: usize,
    total_rows: usize,
}

impl ProviderWriter {
    fn new(path: &Path) -> Result<Self> {
        let schema = Arc::new(Schema::new(vec![
            Field::new("provider_group_id", DataType::Int64, false),
            Field::new("business_name", DataType::Utf8, false),
            Field::new("tin", DataType::Utf8, false),
            Field::new("npi", DataType::Utf8, false),
            Field::new("tin_type", DataType::Utf8, false),
        ]));
        let file = File::create(path).with_context(|| format!("create {:?}", path))?;
        let writer = ArrowWriter::try_new(file, schema.clone(), Some(zstd_props()))?;
        Ok(Self {
            writer,
            schema,
            pg_ids: Int64Builder::with_capacity(BATCH_SIZE),
            bnames: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 24),
            tin_types: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 4),
            tins: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 12),
            npis: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 12),
            count: 0,
            total_rows: 0,
        })
    }

    fn push(&mut self, pg_id: i64, bname: &str, tin: &str, npi: &str, tin_type: &str) -> Result<()> {
        self.pg_ids.append_value(pg_id);
        self.bnames.append_value(bname);
        self.tins.append_value(tin);
        self.tin_types.append_value(tin_type);
        self.npis.append_value(npi);
        self.count += 1;
        self.total_rows += 1;
        if self.count >= BATCH_SIZE {
            self.flush()?;
        }
        Ok(())
    }

    fn flush(&mut self) -> Result<()> {
        if self.count == 0 {
            return Ok(());
        }
        let batch = RecordBatch::try_new(
            self.schema.clone(),
            vec![
                Arc::new(self.pg_ids.finish()),
                Arc::new(self.bnames.finish()),
                Arc::new(self.tins.finish()),
                Arc::new(self.npis.finish()),
                Arc::new(self.tin_types.finish()),
            ],
        )?;
        self.writer.write(&batch)?;
        self.count = 0;
        Ok(())
    }

    fn finish(mut self) -> Result<usize> {
        self.flush()?;
        self.writer.close()?;
        Ok(self.total_rows)
    }
}

struct RatesWriter {
    writer: ArrowWriter<File>,
    schema: Arc<Schema>,
    rg_ids: Int64Builder,
    codes: StringBuilder,
    code_types: StringBuilder,
    classes: StringBuilder,
    neg_types: StringBuilder,
    rates: Float64Builder,
    mods: StringBuilder,
    settings: StringBuilder,
    arrangements: StringBuilder,
    expirations: StringBuilder,
    pos: StringBuilder,
    review: Option<StringBuilder>,
    count: usize,
    total_rows: usize,
}

impl RatesWriter {
    fn new(path: &Path, review: bool) -> Result<Self> {
        let mut fields = vec![
            Field::new("rate_group_id", DataType::Int64, false),
            Field::new("billing_code", DataType::Utf8, false),
            Field::new("billing_code_type", DataType::Utf8, false),
            Field::new("billing_class", DataType::Utf8, false),
            Field::new("negotiated_type", DataType::Utf8, false),
            Field::new("negotiated_rate", DataType::Float64, false),
            Field::new("modifiers", DataType::Utf8, false),
            Field::new("setting", DataType::Utf8, false),
            Field::new("negotiation_arrangement", DataType::Utf8, false),
            Field::new("expiration_date", DataType::Utf8, false),
            Field::new("service_codes", DataType::Utf8, false),
        ];
        if review {
            fields.push(Field::new("review_terms_json", DataType::Utf8, false));
        }
        let schema = Arc::new(Schema::new(fields));
        let file = File::create(path).with_context(|| format!("create {:?}", path))?;
        let writer = ArrowWriter::try_new(file, schema.clone(), Some(zstd_props()))?;
        Ok(Self {
            writer,
            schema,
            rg_ids: Int64Builder::with_capacity(BATCH_SIZE),
            codes: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 8),
            code_types: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 6),
            classes: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 14),
            neg_types: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 12),
            rates: Float64Builder::with_capacity(BATCH_SIZE),
            mods: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 8),
            settings: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 16),
            arrangements: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 16),
            expirations: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 16),
            pos: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 16),
            review: review.then(StringBuilder::new),
            count: 0,
            total_rows: 0,
        })
    }

    #[allow(clippy::too_many_arguments)]
    fn push(
        &mut self,
        rg_id: i64,
        code: &str,
        code_type: &str,
        bclass: &str,
        neg_type: &str,
        rate: f64,
        mods: &str,
        settings: &str,
        arrangements: &str,
        expirations: &str,
        pos: &str,
        context: ReviewTerms<'_>,
    ) -> Result<()> {
        self.rg_ids.append_value(rg_id);
        self.codes.append_value(code);
        self.code_types.append_value(code_type);
        self.classes.append_value(bclass);
        self.neg_types.append_value(neg_type);
        self.rates.append_value(rate);
        self.mods.append_value(mods);
        self.settings.append_value(settings);
        self.arrangements.append_value(arrangements);
        self.expirations.append_value(expirations);
        self.pos.append_value(pos);
        if let Some(review) = &mut self.review {
            review.append_value(serde_json::to_string(&context)?);
        }
        self.count += 1;
        self.total_rows += 1;
        if self.count >= BATCH_SIZE {
            self.flush()?;
        }
        Ok(())
    }

    fn flush(&mut self) -> Result<()> {
        if self.count == 0 {
            return Ok(());
        }
        let mut columns: Vec<arrow::array::ArrayRef> = vec![
            Arc::new(self.rg_ids.finish()),
            Arc::new(self.codes.finish()),
            Arc::new(self.code_types.finish()),
            Arc::new(self.classes.finish()),
            Arc::new(self.neg_types.finish()),
            Arc::new(self.rates.finish()),
            Arc::new(self.mods.finish()),
            Arc::new(self.settings.finish()),
            Arc::new(self.arrangements.finish()),
            Arc::new(self.expirations.finish()),
            Arc::new(self.pos.finish()),
        ];
        if let Some(review) = &mut self.review {
            columns.push(Arc::new(review.finish()));
        }
        let batch = RecordBatch::try_new(self.schema.clone(), columns)?;
        self.writer.write(&batch)?;
        self.count = 0;
        Ok(())
    }

    fn finish(mut self) -> Result<usize> {
        self.flush()?;
        self.writer.close()?;
        Ok(self.total_rows)
    }
}

struct RateProvidersWriter {
    writer: ArrowWriter<File>,
    schema: Arc<Schema>,
    rg_ids: Int64Builder,
    pg_ids: Int64Builder,
    count: usize,
    total_rows: usize,
}

impl RateProvidersWriter {
    fn new(path: &Path) -> Result<Self> {
        let schema = Arc::new(Schema::new(vec![
            Field::new("rate_group_id", DataType::Int64, false),
            Field::new("provider_group_id", DataType::Int64, false),
        ]));
        let file = File::create(path).with_context(|| format!("create {:?}", path))?;
        let writer = ArrowWriter::try_new(file, schema.clone(), Some(zstd_props()))?;
        Ok(Self {
            writer,
            schema,
            rg_ids: Int64Builder::with_capacity(BATCH_SIZE),
            pg_ids: Int64Builder::with_capacity(BATCH_SIZE),
            count: 0,
            total_rows: 0,
        })
    }

    fn push(&mut self, rg_id: i64, pg_id: i64) -> Result<()> {
        self.rg_ids.append_value(rg_id);
        self.pg_ids.append_value(pg_id);
        self.count += 1;
        self.total_rows += 1;
        if self.count >= BATCH_SIZE {
            self.flush()?;
        }
        Ok(())
    }

    fn flush(&mut self) -> Result<()> {
        if self.count == 0 {
            return Ok(());
        }
        let batch = RecordBatch::try_new(
            self.schema.clone(),
            vec![Arc::new(self.rg_ids.finish()), Arc::new(self.pg_ids.finish())],
        )?;
        self.writer.write(&batch)?;
        self.count = 0;
        Ok(())
    }

    fn finish(mut self) -> Result<usize> {
        self.flush()?;
        self.writer.close()?;
        Ok(self.total_rows)
    }
}

struct IngestState {
    allowed_npis: Option<std::collections::HashSet<String>>,
    local_groups: std::collections::HashSet<i64>,
    refs_seen: bool,
    published: PublishedGroups,
    review: Option<ReferenceReview<std::io::BufWriter<File>>>,
    include_inpatient_drg: bool,
    outpatient_only: bool,
    filter_network: bool,
    expected_network: Option<String>,
    prov_writer: ProviderWriter,
    rates_writer: RatesWriter,
    rp_writer: RateProvidersWriter,
    next_rate_group_id: i64,
    items_processed: usize,
    last_updated_on: String,
    reporting_entity: String,
    code_filter: Option<std::collections::HashSet<String>>,
    /// Inline provider groups (TiC v1.0) deduplicated to synthetic negative ids.
    inline_groups: std::collections::HashMap<String, i64>,
    started: Instant,
}

struct ProviderRefsSeq<'a>(&'a mut IngestState);
impl<'de, 'a> de::DeserializeSeed<'de> for ProviderRefsSeq<'a> {
    type Value = ();
    fn deserialize<D: Deserializer<'de>>(self, deserializer: D) -> std::result::Result<(), D::Error> {
        struct SeqV<'a>(&'a mut IngestState);
        impl<'de, 'a> Visitor<'de> for SeqV<'a> {
            type Value = ();
            fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
                f.write_str("provider_references array")
            }
            fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> std::result::Result<(), A::Error> {
                let mut groups = 0usize;
                let mut position = 0;
                loop {
                    let expected = self.0.review.as_ref()
                        .and_then(|r| r.declarations.get(position));
                    if expected == Some(&None) {
                        if seq.next_element::<IgnoredAny>()?.is_none() {
                            return Err(de::Error::custom("declaration disappeared between passes"));
                        }
                        position += 1;
                        continue;
                    }
                    let Some(pr) = seq.next_element::<ProviderReference>()? else { break };
                    if self.0.review.is_some() && expected != Some(&Some(pr.provider_group_id.0)) {
                        return Err(de::Error::custom("declaration changed between passes"));
                    }
                    position += 1;
                    // Check before filtering. A duplicate on another network
                    // would otherwise attach its prices to a retained group.
                    self.0.published.declare(&pr.provider_group_id).map_err(de::Error::custom)?;
                    if let Some(expected) = &self.0.expected_network {
                        if self.0.filter_network {
                            let names = pr.network_name.as_array()
                                .ok_or_else(|| de::Error::custom("missing provider networks"))?;
                            if !names.iter().any(|name| name.as_str() == Some(expected.as_str())) {
                                continue;
                            }
                        } else if !matches!(pr.network_name.as_array().map(Vec::as_slice),
                            Some([name]) if name.as_str() == Some(expected.as_str())) {
                            return Err(de::Error::custom("unexpected provider network"));
                        }
                    }
                    groups += 1;
                    let pg_id = pr.provider_group_id.0;
                    for pg in pr.provider_groups {
                        let (tin, bname, tin_type) = match pg.tin {
                            Some(t) => (t.value.0, t.business_name.0, t.kind.0),
                            None => (String::new(), String::new(), String::new()),
                        };
                        if pg.npi.is_empty() && self.0.allowed_npis.is_none() {
                            self.0
                                .prov_writer
                                .push(pg_id, &bname, &tin, "", &tin_type)
                                .map_err(de::Error::custom)?;
                        } else {
                            for npi in pg.npi {
                                if let Some(ids) = &self.0.allowed_npis {
                                    if !ids.contains(&npi.0) {
                                        continue;
                                    }
                                    self.0.local_groups.insert(pg_id);
                                }
                                if npi.0 == "0" {
                                    continue;
                                }
                                self.0
                                    .prov_writer
                                    .push(pg_id, &bname, &tin, &npi.0, &tin_type)
                                    .map_err(de::Error::custom)?;
                            }
                        }
                    }
                }
                if self.0.review.as_ref().is_some_and(|r| r.declarations.len() != position) {
                    return Err(de::Error::custom("declaration count changed between passes"));
                }
                eprintln!(
                    "[{:.1}s] Ingested {} provider_groups ({} provider rows)",
                    self.0.started.elapsed().as_secs_f64(),
                    groups,
                    self.0.prov_writer.total_rows
                );
                Ok(())
            }
        }
        deserializer.deserialize_seq(SeqV(self.0))
    }
}

struct InNetworkSeq<'a>(&'a mut IngestState);
impl<'de, 'a> de::DeserializeSeed<'de> for InNetworkSeq<'a> {
    type Value = ();
    fn deserialize<D: Deserializer<'de>>(self, deserializer: D) -> std::result::Result<(), D::Error> {
        struct SeqV<'a>(&'a mut IngestState);
        impl<'de, 'a> Visitor<'de> for SeqV<'a> {
            type Value = ();
            fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
                f.write_str("in_network array")
            }
            fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> std::result::Result<(), A::Error> {
                loop {
                    let item = if let Some(review) = &mut self.0.review {
                        let Some(item) = seq.next_element::<InNetworkItem<serde_json::Value>>()?
                            else { break };
                        if self.0.code_filter.as_ref().is_some_and(|filter|
                            !filter.contains(&item.billing_code.0.trim().to_uppercase())
                        ) {
                            self.0.items_processed += 1;
                            continue;
                        }
                        review.item(item, self.0.items_processed).map_err(de::Error::custom)?
                    } else {
                        let Some(item) = seq.next_element::<InNetworkItem>()? else { break };
                        item
                    };
                    self.0.items_processed += 1;
                    let code = item.billing_code.0.trim().to_uppercase();
                    if let Some(ref filter) = self.0.code_filter {
                        if !filter.contains(&code) {
                            continue;
                        }
                    }
                    let code_type = item.billing_code_type.0;
                    for (rate_index, mut nr) in item.negotiated_rates.into_iter().enumerate() {
                        if let Some(ids) = &self.0.allowed_npis {
                            if item.negotiation_arrangement.0 != "ffs" {
                                continue;
                            }
                            if !nr.provider_references.is_empty() && !self.0.refs_seen {
                                return Err(de::Error::custom(
                                    "provider references must precede prices",
                                ));
                            }
                            nr.provider_references
                                .retain(|id| self.0.local_groups.contains(&id.0));
                            for pg in &mut nr.provider_groups {
                                pg.npi.retain(|npi| ids.contains(&npi.0));
                            }
                            nr.provider_groups.retain(|pg| !pg.npi.is_empty());
                        }
                        if self.0.outpatient_only && code_type == "MS-DRG" {
                            if !self.0.include_inpatient_drg || item.negotiation_arrangement.0 != "ffs" {
                                continue;
                            }
                            // A revenue-code restriction can mean just one component
                            // of an admission. Reject mixed and conditional blocks.
                            if nr.negotiated_prices.iter().any(|p| {
                                p.setting.as_ref().and_then(serde_json::Value::as_str) != Some("inpatient")
                                    || p.negotiated_type.0 != "negotiated"
                                    || p.billing_class.0 != "institutional"
                                    || !p.service_code.is_empty()
                                    || !p.billing_code_modifier.is_empty()
                                    || !p.additional_information.as_ref().and_then(serde_json::Value::as_str).is_some_and(|s| s.trim().is_empty())
                            }) {
                                continue;
                            }
                        } else if self.0.outpatient_only {
                            nr.negotiated_prices.retain(|p| {
                                matches!(p.setting.as_ref().and_then(serde_json::Value::as_str), Some("outpatient" | "both"))
                            });
                        }
                        if nr.negotiated_prices.is_empty()
                            || (self.0.rates_writer.review.is_none() && nr.provider_references.is_empty() && nr.provider_groups.is_empty()) {
                            continue;
                        }
                        let rg_id = self.0.next_rate_group_id;
                        self.0.next_rate_group_id += 1;

                        for (price_index, p) in nr.negotiated_prices.into_iter().enumerate() {
                            let mods = if p.billing_code_modifier.is_empty() {
                                String::new()
                            } else {
                                p.billing_code_modifier
                                    .iter()
                                    .map(|m| m.0.as_str())
                                    .collect::<Vec<_>>()
                                    .join(",")
                            };
                            self.0
                                .rates_writer
                                .push(
                                    rg_id,
                                    &code,
                                    &code_type,
                                    &p.billing_class.0,
                                    &p.negotiated_type.0,
                                    p.negotiated_rate,
                                    &mods,
                                    p.setting.as_ref().and_then(serde_json::Value::as_str).unwrap_or(""),
                                    &item.negotiation_arrangement.0,
                                    &p.expiration_date.0,
                                    &p.service_code.iter().map(|c| c.0.as_str()).collect::<Vec<_>>().join(","),
                                    ReviewTerms {
                                        item_index: self.0.items_processed - 1,
                                        rate_index,
                                        price_index,
                                        setting: p.setting.as_ref(),
                                        additional_information: p.additional_information.as_ref(),
                                        billing_code_type_version: item.billing_code_type_version.as_ref(),
                                    },
                                )
                                .map_err(de::Error::custom)?;
                        }
                        if self.0.expected_network.is_some() && !nr.provider_groups.is_empty() {
                            return Err(de::Error::custom("inline group without network evidence"));
                        }
                        for pg in nr.provider_groups {
                            let (tin, bname, tin_type) = match pg.tin {
                                Some(t) => (t.value.0, t.business_name.0, t.kind.0),
                                None => (String::new(), String::new(), String::new()),
                            };
                            let mut npis: Vec<String> = pg.npi.into_iter().map(|n| n.0).collect();
                            npis.sort();
                            let key = serde_json::to_string(&(&tin_type, &tin, &bname, &npis)).map_err(de::Error::custom)?;
                            let next = -(self.0.inline_groups.len() as i64) - 1;
                            let id = match self.0.inline_groups.get(&key) {
                                Some(id) => *id,
                                None => {
                                    self.0.inline_groups.insert(key, next);
                                    for npi in &npis {
                                        self.0.prov_writer.push(next, &bname, &tin, npi, &tin_type).map_err(de::Error::custom)?;
                                    }
                                    next
                                }
                            };
                            self.0.rp_writer.push(rg_id, id).map_err(de::Error::custom)?;
                        }
                        for pref in nr.provider_references {
                            self.0
                                .rp_writer
                                .push(rg_id, pref.0)
                                .map_err(de::Error::custom)?;
                        }
                    }

                    if self.0.items_processed % 5000 == 0 {
                        eprintln!(
                            "[{:.1}s] Processed {} in_network items ({} rate rows, {} link rows)...",
                            self.0.started.elapsed().as_secs_f64(),
                            self.0.items_processed,
                            self.0.rates_writer.total_rows,
                            self.0.rp_writer.total_rows
                        );
                    }
                }
                Ok(())
            }
        }
        deserializer.deserialize_seq(SeqV(self.0))
    }
}

struct RootVisitor<'a>(&'a mut IngestState);
impl<'de, 'a> Visitor<'de> for RootVisitor<'a> {
    type Value = ();
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("TiC root JSON object")
    }
    fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> std::result::Result<(), A::Error> {
        let mut seen = std::collections::HashSet::new();
        while let Some(key) = map.next_key::<String>()? {
            if matches!(key.as_str(), "provider_references" | "in_network" | "reporting_entity_name" | "last_updated_on")
                && !seen.insert(key.clone())
            {
                return Err(de::Error::custom("duplicate root field"));
            }
            match key.as_str() {
                "reporting_entity_name" => {
                    self.0.reporting_entity = map.next_value::<FlexStr>()?.0;
                }
                "last_updated_on" => {
                    self.0.last_updated_on = map.next_value::<FlexStr>()?.0;
                }
                "provider_references" => {
                    map.next_value_seed(ProviderRefsSeq(self.0))?;
                    self.0.refs_seen = true;
                }
                "in_network" => {
                    map.next_value_seed(InNetworkSeq(self.0))?;
                }
                _ => {
                    let _ = map.next_value::<IgnoredAny>()?;
                }
            }
        }
        Ok(())
    }
}

fn ingest_reader<R: Read>(reader: R, state: &mut IngestState) -> Result<()> {
    let buffered = BufReader::with_capacity(1024 * 1024, reader);
    let mut de = serde_json::Deserializer::from_reader(buffered);
    de.deserialize_map(RootVisitor(state))
        .context("failed streaming TiC JSON")?;
    de.end().context("trailing TiC JSON data")?;
    Ok(())
}

fn compressed_input(path: &Path, ext: &str) -> Result<Box<dyn Read>> {
    let file = File::open(path).with_context(|| format!("open {path:?}"))?;
    match ext {
        "gz" => Ok(Box::new(MultiGzDecoder::new(BufReader::with_capacity(1024 * 1024, file)))),
        "zst" => Ok(Box::new(zstd::stream::read::Decoder::new(file)?)),
        _ => anyhow::bail!("--standard requires one .gz or .zst document"),
    }
}

fn with_input<T>(path: &Path, ext: &str, read: impl FnOnce(&mut dyn Read) -> Result<T>) -> Result<T> {
    match ext {
        "gz" | "zst" => read(&mut compressed_input(path, ext)?),
        "zip" => {
            let mut archive = ZipArchive::new(File::open(path)?)?;
            let mut entry = archive.by_index(0)?;
            read(&mut entry)
        }
        _ => read(&mut File::open(path)?),
    }
}

fn main() -> Result<()> {
    let args = Args::parse();
    let ext = args.input.extension().and_then(|e| e.to_str()).unwrap_or("").to_lowercase();
    if args.standard {
        // Validate before opening any output files. The Python adapter retries
        // nonstandard documents through the canonical member converter.
        standard::check(compressed_input(&args.input, &ext)?)
            .context("standard input preflight")?;
    }
    fs::create_dir_all(&args.out_dir)?;

    let code_filter = args.codes.map(|s| {
        s.split(',')
            .map(|c| c.trim().to_uppercase())
            .filter(|c| !c.is_empty())
            .collect()
    });

    let allowed_npis = args
        .npi_list
        .map(fs::read_to_string)
        .transpose()?
        .map(|text| {
            text.lines()
                .filter(|n| !n.is_empty())
                .map(str::to_owned)
                .collect()
        });
    let review = if args.review_terms {
        let log = std::io::BufWriter::new(
            File::create_new(args.out_dir.join("reference_holds.jsonl"))?
        );
        Some(with_input(&args.input, &ext, |r| ReferenceReview::scan(r, log))?)
    } else {
        None
    };
    let mut state = IngestState {
        review,
        allowed_npis,
        local_groups: Default::default(),
        refs_seen: false,
        published: PublishedGroups::default(),
        outpatient_only: args.outpatient_only,
        include_inpatient_drg: args.include_inpatient_drg,
        expected_network: args.expected_network,
        filter_network: args.filter_network,
        prov_writer: ProviderWriter::new(&args.out_dir.join("providers.parquet"))?,
        rates_writer: RatesWriter::new(&args.out_dir.join("rates.parquet"), args.review_terms)?,
        rp_writer: RateProvidersWriter::new(&args.out_dir.join("rate_providers.parquet"))?,
        next_rate_group_id: 1,
        items_processed: 0,
        last_updated_on: String::new(),
        reporting_entity: String::new(),
        code_filter,
        inline_groups: std::collections::HashMap::new(),
        started: Instant::now(),
    };

    with_input(&args.input, &ext, |r| ingest_reader(r, &mut state))?;
    if let Some(review) = &mut state.review {
        anyhow::ensure!(
            review.unique == state.published.0,
            "published references changed between passes"
        );
        std::io::Write::flush(&mut review.log)?;
    }

    let prov_rows = state.prov_writer.finish()?;
    let rate_rows = state.rates_writer.finish()?;
    let rp_rows = state.rp_writer.finish()?;

    let mut meta = serde_json::json!({
        "reporting_entity_name": state.reporting_entity,
        "last_updated_on": state.last_updated_on,
        "items_processed": state.items_processed,
        "provider_rows": prov_rows,
        "rate_rows": rate_rows,
        "rate_provider_rows": rp_rows,
        "elapsed_seconds": state.started.elapsed().as_secs_f64(),
    });
    if let Some(review) = state.review {
        meta["review_terms_only"] = serde_json::Value::Bool(true);
        meta["held_declarations"] = review.held_declarations.into();
        meta["held_rate_blocks"] = review.held_blocks.into();
    }
    fs::write(
        args.out_dir.join("meta.json"),
        serde_json::to_string_pretty(&meta)?,
    )?;

    println!("{}", serde_json::to_string(&meta)?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn references_cannot_round_wrap_or_alias_synthetic_groups() {
        for bad in [
            "-1", "-0", "1.5", "1.0", "1e1", "9223372036854775808", "18446744073709551615",
            r#""9223372036854775808""#, r#""01""#, r#"" 1""#, r#""+1""#, r#""invalid""#,
            r#""""#, "null", "true", "{}", "[]",
        ] {
            let reference = format!(r#"{{"provider_group_id":{bad}}}"#);
            let rate = format!(r#"{{"provider_references":[{bad}]}}"#);
            assert!(serde_json::from_str::<ProviderReference>(&reference).is_err(), "{bad}");
            assert!(serde_json::from_str::<NegotiatedRateBlock>(&rate).is_err(), "{bad}");
        }
        let mut ids = PublishedGroups::default();
        for good in ["0", "1", r#""2""#, "9223372036854775807"] {
            let id = serde_json::from_str::<FlexId>(good).unwrap();
            assert!(ids.declare(&id).is_ok());
        }
        assert!(ids.declare(&serde_json::from_str::<FlexId>(r#""0""#).unwrap()).is_err());
    }

    #[test]
    fn private_terms_keep_omitted_null_and_conditions_distinct() {
        for source in [
            r#"{}"#,
            r#"{"setting":null,"additional_information":null}"#,
            r#"{"setting":"unknown","additional_information":"per day"}"#,
            r#"{"setting":"both","additional_information":{"applies":["A","B"]}}"#,
        ] {
            let p: NegotiatedPrice = serde_json::from_str(source).unwrap();
            let mut context = serde_json::to_value(ReviewTerms {
                item_index: 1,
                rate_index: 2,
                price_index: 3,
                setting: p.setting.as_ref(),
                additional_information: p.additional_information.as_ref(),
                billing_code_type_version: None,
            }).unwrap();
            for key in ["item_index", "rate_index", "price_index"] {
                context.as_object_mut().unwrap().remove(key);
            }
            assert_eq!(context, serde_json::from_str::<serde_json::Value>(source).unwrap());
        }
    }

    #[test]
    fn private_terms_require_unfiltered_prices() {
        let args = ["ingest", "-i", "data.json", "-o", "out", "--review-terms"];
        assert!(Args::try_parse_from(args).is_ok());
        for extra in [
            vec!["--outpatient-only"],
            vec!["--standard"],
            vec!["--npi-list", "subset"],
            vec!["--expected-network", "example", "--filter-network"],
        ] {
            assert!(Args::try_parse_from(args.into_iter().chain(extra)).is_err());
        }
    }

    #[test]
    fn review_quarantines_only_affected_blocks_and_preserves_tokens() {
        let source = br#"{"provider_references":[
            {"provider_group_id":"01"}, {"provider_group_id":1},
            {"provider_group_id":2}, {"provider_group_id":"2"},
            {"provider_group_id":"other"}, {"provider_group_id":0},
            {}, {"provider_group_id":null}
        ]}"#;
        let mut review = ReferenceReview::scan(source.as_slice(), Vec::new()).unwrap();
        assert_eq!(review.held_declarations, 6);
        let input = serde_json::from_str(r#"{"negotiated_rates":[
            {"provider_references":[0,"1"]},
            {"provider_references":["01",1],"negotiated_prices":[{"setting":"both"}]},
            {"provider_references":[2]},
            {"provider_references":[-1,1.3,9223372036854775808,"other",null,false,3]},
            {"provider_groups":[{"npi":["1"]}]}
        ]}"#).unwrap();
        let item = review.item(input, 7).unwrap();
        let rates = item.negotiated_rates;
        assert_eq!(rates[0].provider_references[0].0, 0);
        assert_eq!(rates[0].provider_references[1].0, 1);
        assert_eq!(rates[1].negotiated_prices.len(), 1);
        for rate in &rates[1..4] {
            assert!(rate.provider_references.is_empty());
        }
        assert_eq!(rates[4].provider_groups.len(), 1);
        assert_eq!(review.held_blocks, 3);
        let rows = String::from_utf8(review.log).unwrap();
        let evidence: Vec<serde_json::Value> = rows.lines()
            .map(|line| serde_json::from_str(line).unwrap()).collect();
        assert_eq!(evidence.len(), 9);
        assert_eq!(evidence[0]["raw_id"], "01");
        assert_eq!(evidence[1]["raw_id"], 2);
        assert_eq!(evidence[2]["raw_id"], "2");
        assert_eq!(evidence[6]["raw_references"], serde_json::json!(["01",1]));
        assert_eq!(evidence[6]["item_index"], 7);
        assert_eq!(evidence[6]["rate_index"], 1);
        assert_eq!(evidence[8]["issues"][6]["reason"], "missing declaration");
    }
}
