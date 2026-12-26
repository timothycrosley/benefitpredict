"""Private RBIS exchange design diagnostics. No eligibility or release inference."""

import csv
import hashlib
import json
import shutil
import tempfile
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

ARCHIVE = ROOT / "raw/national-discovery/2026-10-20-synthesis.zip"
SHA = "6852b4888639f26b078af712da05c22c9527eddc25dfe416fa5fbb13d1925887"
VARIANT = b"Exchange variant (no CSR)"
TYPES = {
    b"Combined Medical and Drug EHB Deductible": "ded",
    b"Medical EHB Deductible": "medical_ded",
    b"Drug EHB Deductible": "drug_ded",
    b"Maximum Out of Pocket for Medical and Drug EHB Benefits (Total)": "oop",
    b"Maximum Out of Pocket for Medical EHB Benefits": "medical_oop",
    b"Maximum Out of Pocket for Drug EHB Benefits": "drug_oop",
}
SERVICES = {
    b"Primary Care Visit to Treat an Injury or Illness": "primary",
    b"Specialist Visit": "specialist",
    b"Urgent Care Centers or Facilities": "urgent",
    b"Imaging (CT/PET Scans, MRIs)": "imaging",
    b"Generic Drugs": "generic",
    b"Preferred Brand Drugs": "preferred_brand",
    b"Non-Preferred Brand Drugs": "nonpreferred_brand",
    b"Specialty Drugs": "specialty",
    b"Emergency Room Services": "emergency",
    b"Inpatient Hospital Services (e.g., Hospital Stay)": "inpatient",
    b"Outpatient Surgery Physician/Surgical Services": "outpatient_surgery",
    b"Laboratory Outpatient and Professional Services": "lab",
    b"Preventive Care/Screening/Immunization": "preventive",
    b"Durable Medical Equipment": "equipment",
    b"Mental/Behavioral Health Outpatient Services": "behavioral_outpatient",
}


def checksum(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read_warehouse():
    require(checksum(ARCHIVE) == SHA, "Changed synthesis")
    data = BytesIO()
    with ZipFile(ARCHIVE) as outer, outer.open("2026-10-20-RBIS.zip") as stream:
        shutil.copyfileobj(stream, data, 1024 * 1024)
    return ZipFile(data)


def rows(z, table, width):
    member = "RBIS.INSURANCE_PLAN" + table + "_20261020163407"
    with (
        ZipFile(BytesIO(z.read(member + ".zip"))) as inner,
        inner.open(member + ".dat") as stream,
    ):
        for n, line in enumerate(stream, 1):
            values = line.rstrip(b"\r\n").split(b"|")
            if len(values) != width:
                raise ValueError((member, n, len(values)))
            if n > 1:
                yield n, values


def extract(z, out):
    catalog = {
        r[0]: r
        for _, r in rows(z, "", 37)
        if r[3] == b"Individual"
        and r[4] == b"No"
        and r[12] in (b"Both", b"On the Exchange")
    }
    ids = catalog.keys()
    require(len(ids) == 6786, "Unexpected individual IDs")

    def emit(name, header, values):
        with (out / (name + ".csv")).open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header.split())
            for row in values:
                writer.writerow(
                    [
                        v.decode("ascii").strip() if isinstance(v, bytes) else v
                        for v in row
                    ]
                )
        print(name, flush=True)

    emit(
        "variants",
        "plan_id metal variant integrated_ded integrated_oop multi_tier brochure sbc_url hsa variant_name effective expires lifecycle published network_id formulary_id source_line",
        (
            (
                r[0],
                r[1],
                r[2],
                r[5],
                r[6],
                r[7],
                r[10],
                r[11],
                r[12],
                r[19],
                *[catalog[r[0]][i] for i in (24, 25, 32, 36, 5, 7)],
                n,
            )
            for n, r in rows(z, "_VARIANT", 20)
            if r[0] in ids and r[2] == VARIANT
        ),
    )
    emit(
        "limits",
        "plan_id metal variant kind tier individual family_person family_group default_coinsurance source_line",
        (
            (r[0], r[1], r[2], TYPES[r[4]], r[5], r[6], r[7], r[8], r[9], n)
            for n, r in rows(z, "_VARIANT_DDCTBL_MOOP", 11)
            if r[0] in ids and r[2] == VARIANT and r[4] in TYPES
        ),
    )
    emit(
        "services",
        "plan_id variant service multi_tier tier copay coinsurance source_line",
        (
            (r[0], r[1], SERVICES[r[2]], r[3], r[4], r[5], r[6], n)
            for n, r in rows(z, "_BENEFIT_COST_SHARE", 8)
            if r[0] in ids and r[1] == VARIANT and r[2] in SERVICES
        ),
    )
    emit(
        "coverage",
        "plan_id service ehb covered limited quantity unit source_line",
        (
            (r[0], SERVICES[r[1]], r[2], r[3], r[4], r[5], r[6], n)
            for n, r in rows(z, "_BENEFITS", 12)
            if r[0] in ids and r[1] in SERVICES
        ),
    )


def export(db, scratch, out):
    for name in ["variants", "limits", "services", "coverage"]:
        db.execute(
            f"""create table {name} as select substr(plan_id,6,2) as state,* exclude(source_line),source_line::int as source_line
  from read_csv(?,all_varchar=true,header=true,delim=',',quote='"',escape='"',parallel=false)""",
            [str(scratch / (name + ".csv"))],
        )
    for key in ["variants", "limits", "services", "coverage"]:
        cols = {
            "variants": "plan_id",
            "limits": "plan_id,kind,tier",
            "services": "plan_id,service,tier",
            "coverage": "plan_id,service",
        }[key]
        duplicate = db.execute(
            f"select {cols} from {key} group by all having count(*)>1 limit 1"
        ).fetchone()
        require(not duplicate, f"Duplicate {key} {duplicate}")
    db.execute(r"""create view amounts as select plan_id,kind,
 (case when regexp_full_match(individual,'[0-9]+\.[0-9]{2}') then individual::decimal(12,2)*100 end)::bigint as i,
 (try_cast(replace(regexp_extract(family_group,'^\$((?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,2})?) per group$',1),',','') as decimal(12,2))*100)::bigint as f
 from limits where tier='In Network'""")
    db.execute("""create table base as
 select v.state,v.plan_id,v.metal,v.integrated_ded,v.integrated_oop,v.multi_tier,v.sbc_url,
 d.i ded_individual_cents,d.f ded_family_cents,m.i oop_individual_cents,m.f oop_family_cents,
 md.i medical_ded_individual_cents,md.f medical_ded_family_cents,rx.i drug_ded_individual_cents,rx.f drug_ded_family_cents,
 p.copay primary_copay,p.coinsurance primary_coinsurance,s.copay specialist_copay,s.coinsurance specialist_coinsurance,
 cp.covered primary_coverage,cs.covered specialist_coverage,
 v.effective,v.expires,v.lifecycle,v.published,v.network_id,v.formulary_id,
 (v.effective='2027-01-01' and v.expires='2027-12-31' and v.published='Yes' and v.lifecycle in ('Published','System Validated','Issuer Validated')) as candidate_2027
 from variants v
 left join amounts d on v.plan_id=d.plan_id and d.kind='ded' and v.integrated_ded='Yes'
 left join amounts m on v.plan_id=m.plan_id and m.kind='oop' and v.integrated_oop='Yes'
 left join amounts md on v.plan_id=md.plan_id and md.kind='medical_ded' and v.integrated_ded='No'
 left join amounts rx on v.plan_id=rx.plan_id and rx.kind='drug_ded' and v.integrated_ded='No'
 left join services p on v.plan_id=p.plan_id and p.service='primary' and p.tier='In Network'
 left join services s on v.plan_id=s.plan_id and s.service='specialist' and s.tier='In Network'
 left join coverage cp on v.plan_id=cp.plan_id and cp.service='primary'
 left join coverage cs on v.plan_id=cs.plan_id and cs.service='specialist'""")
    require(
        db.execute(
            "select count(*),count(distinct plan_id),count(distinct state) from base"
        ).fetchone()
        == (6772, 6772, 51),
        "Base key guard",
    )
    result = {}
    for name in ("variants", "limits", "services", "coverage", "base"):
        db.execute(
            f"copy {name} to ? (format parquet,compression zstd)",
            [str(out / (name + ".parquet"))],
        )
        result[name] = db.execute(f"select count(*) from {name}").fetchone()[0]
    return result


def run():
    with reservation(1500000000) as root:
        stage = data_directory(root / "staging/national-coverage")
        out = Path(tempfile.mkdtemp(prefix="rbis-benefits-", dir=stage))
        print(out, flush=True)
        with tempfile.TemporaryDirectory(dir=stage) as tmp:
            with read_warehouse() as z:
                extract(z, Path(tmp))
            del z
            with duckdb.connect(
                config={
                    "threads": 1,
                    "memory_limit": "800MB",
                    "max_temp_directory_size": "0GB",
                }
            ) as db:
                summary = export(db, Path(tmp), out)
        print(summary, flush=True)
        report = {
            "private": True,
            "summary": summary,
            "source": json.loads(ARCHIVE.with_suffix(".json").read_bytes()),
            "files": {f.name: checksum(f) for f in out.glob("*.parquet")},
            "scope": "Preliminary individual medical RBIS exchange variant only. Base amounts are combined medical and drug in-network limits, first tier. Candidate flag checks dates and validation fields only. No final year confirmation, publication, service availability, cost timing, or SBC identity inferred.",
        }
        (out / "metadata.json").write_text(
            json.dumps(report, sort_keys=True, indent=2) + "\n"
        )


if __name__ == "__main__":
    run()
