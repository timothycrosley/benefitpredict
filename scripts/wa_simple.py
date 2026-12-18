"""Offline Washington release builder. Run from the repository root."""

import json
import os
import shutil
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts import wa_lookup as wa
from scripts.wa_storage import ROOT, batch

BASE = ROOT / "staging/wa-simple"
REG = wa.D / "registry.parquet"
CACHE = Path.home() / ".cache/benefitpredict/parquet"
from benefitpredict.regions.wa import wa_data_root

SITE = wa_data_root()
EXTRA = ["ambetter", "ambetter-select", "molina", "uhc", "chpw", "kaiser_nw"]
# BP_WA_LATEST points at inputs from scripts/wa_latest_inputs.py: every code for
# the catalog networks, plus LifeWise Alpine on LifeWise's shared file.
LATEST = os.environ.get("BP_WA_LATEST")
if LATEST:
    BASE = Path(LATEST).resolve()
    if ROOT.resolve() not in BASE.parents:
        raise ValueError(f"BP_WA_LATEST must live under {ROOT}: {BASE}")
    CACHE = BASE / "cache"
    EXTRA = [*EXTRA, "lifewise-alpine"]


def cached(n):
    return CACHE / (("wa_" if n == "kaiser_nw" and not LATEST else "kc_") + n)


def connect(tmp):
    return duckdb.connect(
        config={
            "threads": 12,
            "memory_limit": "42GB",
            "temp_directory": str(tmp / "spill"),
            "max_temp_directory_size": "90GB",
        }
    )


def screen(work):
    wa.D = work
    start = time.monotonic()
    timings = {}

    def mark(stage):
        nonlocal start
        timings[stage] = round(time.monotonic() - start, 3)
        if (work / "meta.json").exists():
            (work / "meta.json").write_bytes(wa.encode([timings, sources, checks]))
        print(stage, timings[stage], flush=True)
        start = time.monotonic()

    _verified, full = wa.scope()
    catalog = json.loads(ZipFile(wa.CAT).read("benefitpredict_data_wa/index.json"))[
        "catalog"
    ]["plans"]
    # Prices are each network's latest disclosure, so every plan year's markets apply.
    plans = {f'{p["year"]}:{p["id"]}': p for p in catalog}
    sources = {n: {"date": s["date"], "coverage": "expanded"} for n, s in full.items()}
    checks = {n: s["sha256"] for n, s in full.items()}
    for n in EXTRA:
        folder = cached(n)
        meta = json.loads((folder / "meta.json").read_bytes()) if (folder / "meta.json").exists() else {}
        sources[n] = {
            "date": meta.get("last_updated_on"),
            "coverage": "expanded" if LATEST else "catalog",
        }
        if meta.get("note"):
            sources[n]["note"] = meta["note"]
        for f in folder.glob("*.*"):
            checks[n + "/" + f.name] = wa.digest(f)
    for f in [
        REG,
        wa.CAT,
        *SITE.glob("*/data/plans.json"),
        SITE / "data/drugs.json",
        SITE / "king/data/services.json",
    ]:
        checks[str(f.relative_to(SITE)) if f.is_relative_to(SITE) else f.name] = (
            wa.digest(f)
        )
    mark("find")
    shutil.copyfile(REG, work / "registry.parquet")
    with connect(work) as db:
        wa.prepare(db, full)
        for n in EXTRA:
            folder = cached(n)
            d = work / ("kc_" + n)
            meta = json.loads((folder / "meta.json").read_bytes()) if (folder / "meta.json").exists() else {}
            shared = work / ("kc_" + meta.get("source_network", n))
            if shared != d and shared.is_dir():
                # Same source file as a network prepared above (LifeWise Alpine
                # shares LifeWise's file): reuse its prepared tables.
                shutil.copytree(shared, d)
                continue
            d.mkdir()
            shutil.copyfile(folder / "providers.parquet", d / "providers.parquet")
            db.execute(
                f"copy (select distinct rate_group_id local_set,provider_group_id pg from '{folder}/rate_providers.parquet') to '{d}/keys.parquet' (format parquet)"
            )
            db.execute(f"""copy (select rate_group_id local_set,billing_code code,upper(billing_code_type) sys,lower(negotiated_type) typ,lower(billing_class) cls,negotiated_rate price,
   to_json(string_split(modifiers,','))::varchar mods,to_json(string_split(service_codes,','))::varchar pos
   from '{folder}/rates.parquet' where negotiated_rate>={wa.web._MIN_RATE} and lower(negotiated_type) not in {wa.web._DOLLAR_TYPES}) to '{d}/rates.parquet' (format parquet)""")
    mark("normalize")
    with connect(work) as db:
        wa.roster(db, sources)
    with connect(work) as db:
        wa.compute(db, plans, sources)
        wa.screen(db, work)
        db.execute(
            f"copy keep to '{work}/keep.parquet' (format parquet,compression zstd)"
        )
    mark("filter")
    (work / "meta.json").write_bytes(wa.encode([timings, sources, checks]))
    return mark


def build(work):
    mark = screen(work)
    from scripts.wa_release import package

    package(work, BASE, mark)


if __name__ == "__main__":
    with batch(180_000_000_000):
        if BASE.resolve() != BASE or BASE.is_mount():
            raise ValueError("unsafe staging")
        BASE.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="refresh-", dir=BASE) as scratch:
            build(Path(scratch))
