//! benefitpredict-ingest: High-speed streaming Transparency in Coverage (TiC) MRF-to-Parquet ingestor.
//!
//! Streams .json, .json.gz, and .json.zip MRF files with constant memory (~50-150 MB)
//! regardless of whether `provider_references` appears before or after `in_network`,
//! emitting 3 Zstd-compressed Parquet tables:
//!   - providers.parquet      (provider_group_id, business_name, tin, npi)
//!   - rates.parquet          (rate_group_id, billing_code, billing_code_type, billing_class,
//!                             negotiated_type, negotiated_rate, modifiers)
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
}

/// Flexible integer/string ID deserializer (handles i64, u64, f64, or numeric string).
#[derive(Debug, Clone)]
struct FlexId(i64);

impl<'de> Deserialize<'de> for FlexId {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> std::result::Result<Self, D::Error> {
        struct FlexIdVisitor;
        impl<'de> Visitor<'de> for FlexIdVisitor {
            type Value = FlexId;
            fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
                f.write_str("an integer, float, or numeric string")
            }
            fn visit_i64<E>(self, v: i64) -> std::result::Result<FlexId, E> {
                Ok(FlexId(v))
            }
            fn visit_u64<E>(self, v: u64) -> std::result::Result<FlexId, E> {
                Ok(FlexId(v as i64))
            }
            fn visit_f64<E>(self, v: f64) -> std::result::Result<FlexId, E> {
                Ok(FlexId(v as i64))
            }
            fn visit_str<E: de::Error>(self, v: &str) -> std::result::Result<FlexId, E> {
                Ok(FlexId(v.trim().parse::<i64>().unwrap_or(0)))
            }
        }
        deserializer.deserialize_any(FlexIdVisitor)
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

#[derive(Deserialize)]
struct NegotiatedPrice {
    #[serde(default)]
    setting: FlexStr,
    #[serde(default)]
    additional_information: serde_json::Value,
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
struct NegotiatedRateBlock {
    #[serde(default, deserialize_with = "null_default")]
    provider_references: Vec<FlexId>,
    /// TiC v1.0 files (e.g. CHPW) list providers inline instead of by reference.
    #[serde(default, deserialize_with = "null_default")]
    provider_groups: Vec<ProviderGroup>,
    // Some v1.1 feeds, including CDPHP, use the singular key for this array.
    #[serde(default, alias = "negotiated_price")]
    negotiated_prices: Vec<NegotiatedPrice>,
}

#[derive(Deserialize)]
struct InNetworkItem {
    #[serde(default)]
    negotiation_arrangement: FlexStr,
    #[serde(default)]
    billing_code: FlexStr,
    #[serde(default)]
    billing_code_type: FlexStr,
    #[serde(default)]
    negotiated_rates: Vec<NegotiatedRateBlock>,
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
        ]));
        let file = File::create(path).with_context(|| format!("create {:?}", path))?;
        let writer = ArrowWriter::try_new(file, schema.clone(), Some(zstd_props()))?;
        Ok(Self {
            writer,
            schema,
            pg_ids: Int64Builder::with_capacity(BATCH_SIZE),
            bnames: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 24),
            tins: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 12),
            npis: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 12),
            count: 0,
            total_rows: 0,
        })
    }

    fn push(&mut self, pg_id: i64, bname: &str, tin: &str, npi: &str) -> Result<()> {
        self.pg_ids.append_value(pg_id);
        self.bnames.append_value(bname);
        self.tins.append_value(tin);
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
    pos: StringBuilder,
    count: usize,
    total_rows: usize,
}

impl RatesWriter {
    fn new(path: &Path) -> Result<Self> {
        let schema = Arc::new(Schema::new(vec![
            Field::new("rate_group_id", DataType::Int64, false),
            Field::new("billing_code", DataType::Utf8, false),
            Field::new("billing_code_type", DataType::Utf8, false),
            Field::new("billing_class", DataType::Utf8, false),
            Field::new("negotiated_type", DataType::Utf8, false),
            Field::new("negotiated_rate", DataType::Float64, false),
            Field::new("modifiers", DataType::Utf8, false),
            Field::new("service_codes", DataType::Utf8, false),
        ]));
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
            pos: StringBuilder::with_capacity(BATCH_SIZE, BATCH_SIZE * 16),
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
        pos: &str,
    ) -> Result<()> {
        self.rg_ids.append_value(rg_id);
        self.codes.append_value(code);
        self.code_types.append_value(code_type);
        self.classes.append_value(bclass);
        self.neg_types.append_value(neg_type);
        self.rates.append_value(rate);
        self.mods.append_value(mods);
        self.pos.append_value(pos);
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
                Arc::new(self.rg_ids.finish()),
                Arc::new(self.codes.finish()),
                Arc::new(self.code_types.finish()),
                Arc::new(self.classes.finish()),
                Arc::new(self.neg_types.finish()),
                Arc::new(self.rates.finish()),
                Arc::new(self.mods.finish()),
                Arc::new(self.pos.finish()),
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
                while let Some(pr) = seq.next_element::<ProviderReference>()? {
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
                        let (tin, bname) = match pg.tin {
                            Some(t) => (t.value.0, t.business_name.0),
                            None => (String::new(), String::new()),
                        };
                        if pg.npi.is_empty() && self.0.allowed_npis.is_none() {
                            self.0
                                .prov_writer
                                .push(pg_id, &bname, &tin, "")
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
                                    .push(pg_id, &bname, &tin, &npi.0)
                                    .map_err(de::Error::custom)?;
                            }
                        }
                    }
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
                while let Some(item) = seq.next_element::<InNetworkItem>()? {
                    self.0.items_processed += 1;
                    let code = item.billing_code.0.trim().to_uppercase();
                    if let Some(ref filter) = self.0.code_filter {
                        if !filter.contains(&code) {
                            continue;
                        }
                    }
                    let code_type = item.billing_code_type.0;
                    for mut nr in item.negotiated_rates {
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
                                p.setting.0 != "inpatient"
                                    || p.negotiated_type.0 != "negotiated"
                                    || p.billing_class.0 != "institutional"
                                    || !p.service_code.is_empty()
                                    || !p.billing_code_modifier.is_empty()
                                    || !p.additional_information.as_str().is_some_and(|s| s.trim().is_empty())
                            }) {
                                continue;
                            }
                        } else if self.0.outpatient_only {
                            nr.negotiated_prices.retain(|p| {
                                matches!(p.setting.0.as_str(), "outpatient" | "both")
                            });
                        }
                        if nr.negotiated_prices.is_empty()
                            || (nr.provider_references.is_empty() && nr.provider_groups.is_empty()) {
                            continue;
                        }
                        let rg_id = self.0.next_rate_group_id;
                        self.0.next_rate_group_id += 1;

                        for p in nr.negotiated_prices {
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
                                    &p.service_code.iter().map(|c| c.0.as_str()).collect::<Vec<_>>().join(","),
                                )
                                .map_err(de::Error::custom)?;
                        }
                        if self.0.expected_network.is_some() && !nr.provider_groups.is_empty() {
                            return Err(de::Error::custom("inline group without network evidence"));
                        }
                        for pg in nr.provider_groups {
                            let (tin, bname) = match pg.tin {
                                Some(t) => (t.value.0, t.business_name.0),
                                None => (String::new(), String::new()),
                            };
                            let mut npis: Vec<String> = pg.npi.into_iter().map(|n| n.0).collect();
                            npis.sort();
                            let key = format!("{}|{}", tin, npis.join(","));
                            let next = -(self.0.inline_groups.len() as i64) - 1;
                            let id = match self.0.inline_groups.get(&key) {
                                Some(id) => *id,
                                None => {
                                    self.0.inline_groups.insert(key, next);
                                    for npi in &npis {
                                        self.0.prov_writer.push(next, &bname, &tin, npi).map_err(de::Error::custom)?;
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
        while let Some(key) = map.next_key::<String>()? {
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
    let mut state = IngestState {
        allowed_npis,
        local_groups: Default::default(),
        refs_seen: false,
        outpatient_only: args.outpatient_only,
        include_inpatient_drg: args.include_inpatient_drg,
        expected_network: args.expected_network,
        filter_network: args.filter_network,
        prov_writer: ProviderWriter::new(&args.out_dir.join("providers.parquet"))?,
        rates_writer: RatesWriter::new(&args.out_dir.join("rates.parquet"))?,
        rp_writer: RateProvidersWriter::new(&args.out_dir.join("rate_providers.parquet"))?,
        next_rate_group_id: 1,
        items_processed: 0,
        last_updated_on: String::new(),
        reporting_entity: String::new(),
        code_filter,
        inline_groups: std::collections::HashMap::new(),
        started: Instant::now(),
    };

    match ext.as_str() {
        "gz" | "zst" => {
            ingest_reader(compressed_input(&args.input, &ext)?, &mut state)?;
        }
        "zip" => {
            let file = File::open(&args.input)?;
            let mut archive = ZipArchive::new(file)?;
            let entry = archive.by_index(0)?;
            ingest_reader(entry, &mut state)?;
        }
        _ => {
            ingest_reader(File::open(&args.input)?, &mut state)?;
        }
    }

    let prov_rows = state.prov_writer.finish()?;
    let rate_rows = state.rates_writer.finish()?;
    let rp_rows = state.rp_writer.finish()?;

    let meta = serde_json::json!({
        "reporting_entity_name": state.reporting_entity,
        "last_updated_on": state.last_updated_on,
        "items_processed": state.items_processed,
        "provider_rows": prov_rows,
        "rate_rows": rate_rows,
        "rate_provider_rows": rp_rows,
        "elapsed_seconds": state.started.elapsed().as_secs_f64(),
    });
    fs::write(
        args.out_dir.join("meta.json"),
        serde_json::to_string_pretty(&meta)?,
    )?;

    println!("{}", serde_json::to_string(&meta)?);
    Ok(())
}
