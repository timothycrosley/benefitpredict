//! Private practice screening for normalized disclosures. Each task has an
//! independent provider namespace. Ordered rate and link streams never need
//! to be materialized as one joined relation.
use anyhow::{ensure, Context, Result};
use arrow::array::{Array, BooleanArray, Float64Array, Int64Array, StringArray};
use arrow::record_batch::RecordBatch;
use flate2::{write::GzEncoder, Compression};
use parquet::arrow::arrow_reader::{ParquetRecordBatchReader, ParquetRecordBatchReaderBuilder};
use std::collections::{HashMap, HashSet};
use std::fs::{self, File};
use std::io::{BufWriter, Write};
use std::path::Path;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;

type Rule = (usize, String, Vec<String>);
type Rules = (Vec<String>, Vec<String>, HashMap<String, Vec<Rule>>);
type Job = (String, u64, HashMap<String, (bool, Vec<String>)>, u64, u64);
type Map<K, V> = HashMap<K, V, std::hash::BuildHasherDefault<std::hash::DefaultHasher>>;

fn reader(path: &Path) -> Result<ParquetRecordBatchReader> {
    Ok(ParquetRecordBatchReaderBuilder::try_new(File::open(path)?)?
        .with_batch_size(65536)
        .build()?)
}
fn col<'a, T: 'static>(batch: &'a RecordBatch, name: &str) -> &'a T {
    batch
        .column_by_name(name)
        .unwrap()
        .as_any()
        .downcast_ref()
        .unwrap()
}
fn text(a: &StringArray, i: usize) -> &str {
    if a.is_null(i) {
        ""
    } else {
        a.value(i)
    }
}
struct Provider {
    county: usize,
    city: String,
    name: String,
    hits: u64,
    person: bool,
    supplier: bool,
}
struct Registry {
    index: Vec<u32>,
    rows: Vec<(u32, Provider)>,
}
fn npi(s: &str) -> Option<u32> {
    if s.len() != 10 {
        return None;
    }
    let n = s.parse::<u32>().ok()?;
    (1_000_000_000..3_000_000_000).contains(&n).then_some(n)
}
fn slot(n: u32) -> usize {
    ((n - 1_000_000_000) / 10) as usize
}
impl Registry {
    fn read(path: &Path) -> Result<Self> {
        // The check digit is part of identity. Keep the entire NPI for
        // equality and reject a registry with colliding prefix entries.
        let mut index = vec![u32::MAX; 200_000_000];
        let mut rows = Vec::new();
        for batch in reader(path)? {
            let b = batch?;
            let ids = col::<StringArray>(&b, "npi");
            let counties = col::<StringArray>(&b, "county");
            let cities = col::<StringArray>(&b, "city");
            let names = col::<StringArray>(&b, "organization");
            let hits = col::<Int64Array>(&b, "mask");
            let persons = col::<BooleanArray>(&b, "person");
            let suppliers = col::<BooleanArray>(&b, "supplier");
            for i in 0..b.num_rows() {
                let n = npi(ids.value(i)).context("registry NPI")?;
                ensure!(index[slot(n)] == u32::MAX, "duplicate provider prefix");
                index[slot(n)] = rows.len() as u32;
                rows.push((
                    n,
                    Provider {
                        county: counties.value(i).parse()?,
                        city: text(cities, i).into(),
                        name: text(names, i).into(),
                        hits: hits.value(i) as u64,
                        person: persons.value(i),
                        supplier: suppliers.value(i),
                    },
                ));
            }
        }
        Ok(Self { index, rows })
    }
    fn find(&self, n: u32) -> Option<&Provider> {
        let (actual, row) = self.rows.get(self.index[slot(n)] as usize)?;
        (*actual == n).then_some(row)
    }
}

#[derive(Default)]
struct Practice {
    county: usize,
    org: String,
    names: Map<String, u64>,
    cities: Map<String, u64>,
    persons: u32,
    members: Map<u32, u64>,
    kinds: u64,
    supplier: bool,
    eligible: u64,
    uhc: bool,
}
fn mode(counts: &Map<String, u64>) -> &str {
    counts
        .iter()
        .max_by(|(a, n), (b, m)| n.cmp(m).then(b.cmp(a)))
        .unwrap()
        .0
}
fn allowed(
    role: &str,
    hits: usize,
    total: usize,
    organization: bool,
    supplier: bool,
    persons: u32,
) -> bool {
    (hits >= 3
        || if matches!(role, "imaging" | "mammo") {
            organization
        } else {
            hits * 5 >= total
        })
        && (!matches!(role, "dme" | "cpap" | "brace") || supplier || persons <= 12)
}
fn valid_name(raw: &str) -> bool {
    if !raw.bytes().any(|c| c.is_ascii_alphabetic()) {
        return false;
    }
    let lower = raw.to_ascii_lowercase();
    !lower.contains("vamc")
        && !lower.contains("veterans")
        && !matches!(lower.as_str(), "unknown" | "not available" | "redacted")
}
fn org_key(tin: &str, raw: &str) -> String {
    let digits: String = tin.chars().filter(|c| c.is_ascii_digit()).collect();
    if digits.len() == 9 && digits.bytes().any(|c| c != digits.as_bytes()[0]) {
        format!("t{digits}")
    } else {
        format!("n{}", raw.to_uppercase())
    }
}
#[derive(Default)]
struct Group {
    members: Vec<(u32, u32)>,
    mask: u64,
}
#[derive(Default)]
struct Roster {
    groups: Map<i64, Group>,
    practices: Vec<Practice>,
}
fn roster(path: &Path, reg: &Registry, rules: &Rules, job: &Job) -> Result<Roster> {
    let mut areas = vec![None; 100000];
    for (uhc, counties) in job.2.values() {
        for county in counties {
            areas[county.parse::<usize>()?] = Some(*uhc);
        }
    }
    let mut roster = Roster::default();
    let mut ids = Map::default();
    let mut nrows = 0;
    // Cache repeated organization keys and the last group in a run.
    let mut last: Option<(usize, String, String, u32)> = None;
    for batch in reader(path)? {
        let b = batch?;
        let pg = col::<Int64Array>(&b, "provider_group_id");
        let names = col::<StringArray>(&b, "business_name");
        let tins = col::<StringArray>(&b, "tin");
        let npis = col::<StringArray>(&b, "npi");
        nrows += b.num_rows() as u64;
        for i in 0..b.num_rows() {
            let Some(n) = npi(text(npis, i)) else {
                continue;
            };
            let Some(p) = reg.find(n) else { continue };
            let Some(uhc) = areas[p.county] else { continue };
            let mut name = text(names, i).trim();
            if name.is_empty() {
                name = &p.name;
            }
            let tin = text(tins, i);
            let id = match &last {
                Some((c, t, k, id)) if *c == p.county && t == tin && k == name => *id,
                _ => {
                    if !valid_name(name) {
                        continue;
                    }
                    let key = org_key(tin, name);
                    let id = *ids.entry((p.county, key.clone())).or_insert_with(|| {
                        let id = roster.practices.len() as u32;
                        roster.practices.push(Practice {
                            county: p.county,
                            org: key,
                            uhc,
                            ..Default::default()
                        });
                        id
                    });
                    last = Some((p.county, tin.into(), name.into(), id));
                    id
                }
            };
            let pr = &mut roster.practices[id as usize];
            if pr.members.insert(n, p.hits).is_none() {
                pr.persons += p.person as u32;
                pr.supplier |= p.supplier;
                if !p.person {
                    pr.kinds |= p.hits;
                }
            }
            if let Some(v) = pr.names.get_mut(name) {
                *v += 1
            } else {
                pr.names.insert(name.into(), 1);
            }
            if let Some(v) = pr.cities.get_mut(&p.city) {
                *v += 1
            } else {
                pr.cities.insert(p.city.clone(), 1);
            }
            if p.hits != 0 {
                roster
                    .groups
                    .entry(pg.value(i))
                    .or_default()
                    .members
                    .push((id, n));
            }
        }
    }
    ensure!(nrows == job.3, "provider row count");
    for pr in &mut roster.practices {
        let mut counts = [0usize; 64];
        for &mask in pr.members.values() {
            let mut m = mask;
            while m != 0 {
                counts[m.trailing_zeros() as usize] += 1;
                m &= m - 1;
            }
        }
        for (i, role) in rules.0.iter().enumerate() {
            if allowed(
                role,
                counts[i],
                pr.members.len(),
                pr.kinds & (1 << i) != 0,
                pr.supplier,
                pr.persons,
            ) {
                pr.eligible |= 1 << i;
            }
        }
    }
    roster.groups.retain(|_, group| {
        group.members.sort_unstable();
        group.members.dedup();
        group.members.retain(|&(id, n)| {
            let pr = &roster.practices[id as usize];
            let mask = pr.eligible & pr.members[&n];
            group.mask |= mask;
            mask != 0
        });
        group.mask != 0
    });
    Ok(roster)
}

// Both Parquet streams are emitted in rate_group_id order by the normalizer.
struct Links {
    reader: ParquetRecordBatchReader,
    batch: Option<RecordBatch>,
    cursor: usize,
    last: i64,
    previous_link: i64,
    count: u64,
    ids: Vec<i64>,
}
impl Links {
    fn new(path: &Path) -> Result<Self> {
        Ok(Self {
            reader: reader(path)?,
            batch: None,
            cursor: 0,
            last: -1,
            previous_link: -1,
            count: 0,
            ids: Vec::new(),
        })
    }
    fn advance(&mut self, target: i64) -> Result<()> {
        if self.last == target {
            return Ok(());
        }
        ensure!(target > self.last, "unsorted rates");
        self.ids.clear();
        self.last = target;
        loop {
            if self
                .batch
                .as_ref()
                .is_none_or(|b| self.cursor >= b.num_rows())
            {
                self.batch = self.reader.next().transpose()?;
                self.cursor = 0;
            }
            let Some(b) = &self.batch else { break };
            let keys = col::<Int64Array>(b, "rate_group_id").values();
            let groups = col::<Int64Array>(b, "provider_group_id").values();
            if keys[self.cursor] > target {
                break;
            }
            while self.cursor < keys.len() && keys[self.cursor] <= target {
                ensure!(
                    keys[self.cursor] >= self.previous_link,
                    "unordered provider links"
                );
                self.previous_link = keys[self.cursor];
                if keys[self.cursor] == target {
                    self.ids.push(groups[self.cursor])
                }
                self.cursor += 1;
                self.count += 1;
            }
        }
        Ok(())
    }
}

fn rank(mods: &str, pos: &str, rule: &Rule, benign: &[String]) -> Option<u8> {
    let mut any = false;
    let mut place = false;
    for item in pos.split(',').map(str::trim).filter(|s| !s.is_empty()) {
        any = true;
        if item.starts_with("CSTM") || rule.2.iter().any(|s| s == item) {
            place = true;
            break;
        }
    }
    if any && !place {
        return None;
    }
    let mut found = false;
    let mut other = false;
    for m in mods.split(',').map(str::trim).filter(|s| !s.is_empty()) {
        if m.eq_ignore_ascii_case(&rule.1) {
            found = true;
            continue;
        }
        if rule.1.is_empty() {
            if !benign.iter().any(|s| s.eq_ignore_ascii_case(m)) {
                return None;
            }
        } else if ["NU", "RR", "UE"].iter().any(|s| m.eq_ignore_ascii_case(s)) {
            return None;
        }
        other = true;
    }
    if rule.1.is_empty() || found {
        Some(other as u8)
    } else if rule.1 == "NU" && !other {
        Some(2)
    } else {
        None
    }
}
fn system(code: &str, sys: &str) -> bool {
    if code.starts_with("MS-DRG-") {
        return sys.eq_ignore_ascii_case("MS-DRG");
    }
    (sys.eq_ignore_ascii_case("CPT") && code.as_bytes()[0].is_ascii_digit())
        || ["HCPCS", "HCPCS/CPT", "CPT/HCPCS"]
            .iter()
            .any(|s| s.eq_ignore_ascii_case(sys))
}
const BASIS: [&str; 3] = ["negotiated", "fee schedule", "derived"];
#[derive(Default)]
struct Observations {
    best: u8,
    values: Vec<(f64, u32)>,
}
impl Observations {
    fn record(&mut self, score: u8, amount: f64, weight: u32) {
        if self.values.is_empty() || score < self.best {
            self.values.clear();
            self.best = score;
        }
        if score == self.best {
            self.values.push((amount, weight))
        }
    }
    fn cents(&mut self) -> u64 {
        self.values.sort_unstable_by(|a, b| a.0.total_cmp(&b.0));
        let total: u64 = self.values.iter().map(|x| x.1 as u64).sum();
        let mut cum = 0;
        let mut left = None;
        for (amount, w) in &self.values {
            cum += *w as u64;
            if cum >= total.div_ceil(2) {
                left.get_or_insert(*amount);
            }
            if cum > total / 2 {
                return ((left.unwrap() + amount) * 50.).round() as u64;
            }
        }
        unreachable!()
    }
}
fn weights(roster: &Roster, ids: &[i64], role: usize) -> Vec<(u32, u32)> {
    let mut members = Vec::new();
    for id in ids {
        let Some(group) = roster.groups.get(id) else {
            continue;
        };
        if group.mask & (1 << role) == 0 {
            continue;
        }
        for &(org, npi) in &group.members {
            let pr = &roster.practices[org as usize];
            if pr.eligible & pr.members[&npi] & (1 << role) != 0 {
                members.push((org, npi))
            }
        }
    }
    if ids.len() > 1 {
        members.sort_unstable();
        members.dedup();
    }
    members
        .chunk_by(|a, b| a.0 == b.0)
        .map(|chunk| (chunk[0].0, chunk.len().min(50) as u32))
        .collect()
}

type Key<'a> = (u32, &'a str, usize, u8);
fn calculate<'a>(
    source: &Path,
    rules: &'a Rules,
    job: &Job,
    roster: &Roster,
) -> Result<Map<Key<'a>, Observations>> {
    let mut links = Links::new(&source.join("rate_providers.parquet"))?;
    let mut cache: Vec<Map<Vec<i64>, Vec<(u32, u32)>>> =
        rules.0.iter().map(|_| Map::default()).collect();
    let mut cached = 0;
    let mut observations = Map::default();
    let mut count = 0;
    // The first member of a combined archive can start at zero.
    let mut prev = -1;
    let mut seen = Vec::new();
    for batch in reader(&source.join("rates.parquet"))? {
        let b = batch?;
        let groups = col::<Int64Array>(&b, "rate_group_id");
        let codes = col::<StringArray>(&b, "billing_code");
        let systems = col::<StringArray>(&b, "billing_code_type");
        let classes = col::<StringArray>(&b, "billing_class");
        let bases = col::<StringArray>(&b, "negotiated_type");
        let amounts = col::<Float64Array>(&b, "negotiated_rate");
        let mods = col::<StringArray>(&b, "modifiers");
        let pos = col::<StringArray>(&b, "service_codes");
        count += b.num_rows() as u64;
        for i in 0..b.num_rows() {
            let rg = groups.value(i);
            ensure!(rg >= prev && rg >= 0, "unordered rates");
            if rg != prev {
                seen.clear();
                prev = rg;
            }
            let amount = amounts.value(i);
            if !amount.is_finite() || !(0.20..=10_000_000.).contains(&amount) {
                continue;
            }
            let mut code = text(codes, i);
            let sys = text(systems, i);
            let drg;
            if code.len() == 3 && sys.eq_ignore_ascii_case("MS-DRG") {
                drg = format!("MS-DRG-{code}");
                code = &drg;
            } else if code.len() != 5 {
                continue;
            }
            let Some((key, choices)) = rules.2.get_key_value(code) else {
                continue;
            };
            if !system(key, sys) {
                continue;
            }
            let cls = text(classes, i);
            let inst = cls.eq_ignore_ascii_case("institutional");
            if !inst
                && !cls.eq_ignore_ascii_case("both")
                && !cls.eq_ignore_ascii_case("professional")
            {
                continue;
            }
            let Some(basis) = BASIS
                .iter()
                .position(|v| v.eq_ignore_ascii_case(text(bases, i).trim()))
            else {
                continue;
            };
            for (j, rule) in choices.iter().enumerate() {
                let Some(priority) = rank(text(mods, i), text(pos, i), rule, &rules.1) else {
                    continue;
                };
                let entry = (key.as_str(), j, basis, priority, inst, amount);
                if seen.contains(&entry) {
                    continue;
                }
                seen.push(entry);
                links.advance(rg)?;
                if links.ids.is_empty() {
                    continue;
                }
                let by_group = &mut cache[rule.0];
                let owned;
                let matched = if let Some(value) = by_group.get(&links.ids) {
                    value
                } else {
                    let value = weights(roster, &links.ids, rule.0);
                    if cached < 2_000_000 && links.ids.len() + value.len() < 20000 {
                        cached += links.ids.len() + value.len() + 8;
                        by_group.entry(links.ids.clone()).or_insert(value)
                    } else {
                        owned = value;
                        &owned
                    }
                };
                for &(id, w) in matched {
                    let score = priority
                        + if inst && !roster.practices[id as usize].uhc {
                            10
                        } else {
                            0
                        };
                    let samples: &mut Observations = observations
                        .entry((id, key.as_str(), j, basis as u8))
                        .or_default();
                    samples.record(score, amount, w);
                }
            }
        }
    }
    links.advance(i64::MAX)?;
    ensure!(
        count == job.1 && links.count == job.4,
        "input row count mismatch"
    );
    Ok(observations)
}

fn process(root: &Path, out: &Path, reg: &Registry, rules: &Rules, job: &Job) -> Result<usize> {
    let id = &job.0;
    ensure!(
        id.len() == 64 && id.bytes().all(|c| c.is_ascii_hexdigit()),
        "source identity"
    );
    let source = root.join(id);
    let dest = out.join(id);
    let tmp = out.join(format!("{id}.tmp"));
    let roster = roster(&source.join("providers.parquet"), reg, rules, job)?;
    let rates = if roster.groups.is_empty() {
        Map::default()
    } else {
        calculate(&source, rules, job, &roster)?
    };
    let count = rates.len();
    fs::create_dir_all(&tmp)?;
    let mut orgs = HashSet::new();
    let mut prices = GzEncoder::new(
        BufWriter::new(File::create(tmp.join("rates.tsv.gz"))?),
        Compression::fast(),
    );
    for ((id, code, j, basis), mut obs) in rates {
        orgs.insert(id);
        let rule = &rules.2[code][j];
        writeln!(
            prices,
            "{}\t{}\t{}\t{}\t{}\t{}",
            id,
            code,
            rules.0[rule.0],
            rule.1,
            BASIS[basis as usize],
            obs.cents()
        )?;
    }
    prices.finish()?.flush()?;
    let mut providers = BufWriter::new(File::create(tmp.join("providers.jsonl"))?);
    for idx in orgs {
        let p = &roster.practices[idx as usize];
        let value = serde_json::json!({"id":idx,"county":format!("{:05}",p.county),"org":p.org,
           "practice":mode(&p.names),"city":mode(&p.cities),"size":p.members.len()});
        writeln!(providers, "{value}")?;
    }
    providers.flush()?;
    fs::write(tmp.join("count"), count.to_string())?;
    fs::rename(tmp, dest)?;
    Ok(count)
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure!(
        args.len() == 4,
        "Pass normalized source path, private work path and worker count via scripts.broad_roster"
    );
    let root = Path::new(&args[1]);
    let work = Path::new(&args[2]);
    let threads: usize = args[3].parse()?;
    ensure!((3..=24).contains(&threads), "worker count");
    let out = work.join("prices");
    let rules: Rules = serde_json::from_reader(File::open(work.join("rules.json"))?)?;
    let jobs: Vec<Job> = serde_json::from_reader(File::open(work.join("jobs.json"))?)?;
    let reg = Registry::read(&work.join("registry.parquet"))?;
    let mut queues = [vec![], vec![]];
    for (i, job) in jobs.iter().enumerate() {
        if out.join(&job.0).join("count").is_file() {
            continue;
        }
        let heavy = job.3 > 350_000_000;
        queues[heavy as usize].push(i);
    }
    for queue in &mut queues {
        queue.sort_by_key(|&i| std::cmp::Reverse(jobs[i].4 + jobs[i].3 * 3 + jobs[i].1 * 4));
    }
    println!(
        "Pending {} ordinary {} large",
        queues[0].len(),
        queues[1].len()
    );
    let next = [AtomicUsize::new(0), AtomicUsize::new(0)];
    let done = AtomicUsize::new(0);
    let failed = AtomicUsize::new(0);
    let worker = |kind: usize| {
        while let Some(&i) = queues[kind].get(next[kind].fetch_add(1, Ordering::Relaxed)) {
            let now = Instant::now();
            let job = &jobs[i];
            match process(root, &out, &reg, &rules, job) {
                Ok(n) => {
                    let num = done.fetch_add(1, Ordering::Relaxed) + 1;
                    if num % 100 == 0 || n > 50000 || kind == 1 || num < 20 {
                        println!(
                            "done {num} source {i} records {n} seconds {:.1}",
                            now.elapsed().as_secs_f64()
                        );
                    }
                }
                Err(e) => {
                    eprintln!("Error {i} {e:#}");
                    failed.fetch_add(1, Ordering::Relaxed);
                }
            }
        }
    };
    std::thread::scope(|s| {
        for i in 0..threads {
            let f = &worker;
            s.spawn(move || {
                // Limit simultaneous very large rosters. Once the smaller
                // jobs finish, let their workers help with the remaining ones.
                if i < 2 {
                    f(1);
                }
                f(0);
                if (2..8).contains(&i) {
                    f(1);
                }
            });
        }
    });
    ensure!(failed.load(Ordering::Relaxed) == 0, "failed sources");
    println!("Completed {} sources", jobs.len());
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keep_price_units_and_places_separate() {
        let purchase = (0, "NU".into(), vec!["12".into()]);
        assert_eq!(rank("NU", "11,12", &purchase, &[]), Some(0));
        assert_eq!(rank("", "12", &purchase, &[]), Some(2));
        assert_eq!(rank("NU,RR", "12", &purchase, &[]), None);
        assert_eq!(rank("NU", "21", &purchase, &[]), None);
        let plain = (1, "".into(), vec!["11".into()]);
        assert_eq!(rank("26", "11", &plain, &[]), None);
        assert_eq!(rank("25", "11", &plain, &["25".into()]), Some(1));
        assert!(!system("J1745", "CPT"));
        assert!(!system("MS-DRG-470", "HCPCS"));
        assert!(system("MS-DRG-470", "ms-drg"));
        assert!(system("00142", "CPT/HCPCS"));
    }

    #[test]
    fn specialty_and_equipment_thresholds() {
        assert!(!allowed("imaging", 2, 2, false, false, 2));
        assert!(allowed("imaging", 1, 6, true, false, 5));
        assert!(!allowed("ortho", 1, 6, false, false, 6));
        assert!(allowed("ortho", 1, 5, false, false, 5));
        assert!(!allowed("brace", 3, 14, false, false, 13));
        assert!(allowed("brace", 3, 14, false, true, 13));
    }

    #[test]
    fn overlapping_groups_count_each_matching_practitioner_once() {
        let mut roster = Roster::default();
        let mut p = Practice {
            eligible: 1,
            ..Default::default()
        };
        p.members.extend([(10, 1), (11, 1), (12, 2)]);
        roster.practices.push(p);
        for i in [0, 2] {
            roster.groups.insert(
                i,
                Group {
                    members: vec![(0, 10), (0, 11), (0, 12)],
                    mask: 1,
                },
            );
        }
        assert_eq!(weights(&roster, &[0, 2], 0), vec![(0, 2)]);
        assert!(weights(&roster, &[0, 2], 1).is_empty());
    }

    #[test]
    fn weighted_median_uses_only_best_ranked_observations() {
        let mut data = Observations::default();
        data.record(10, 500., 40);
        data.record(0, 10., 2);
        data.record(0, 40., 1);
        data.record(0, 30., 1);
        data.record(1, 300., 40);
        assert_eq!(data.cents(), 2000);
        data.record(0, 40., 1);
        assert_eq!(data.cents(), 3000);
    }
}
