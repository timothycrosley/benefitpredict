"""Reconcile the local distribution trees from disk. No external writes."""

import gzip
import hashlib
import json
import shutil
from itertools import groupby

from scripts.rc_providers import BASE, BILLING, HF, OUT, REVS, WEB, connect, stream


def verify(db, payer, base=BASE, hf_root=HF, web_root=WEB):
    hf = hf_root / payer
    web = web_root / payer

    def read(name):
        return json.loads(gzip.decompress((web / (name + ".json.gz")).read_bytes()))

    report = json.loads((base / payer / "report.json").read_text())
    for key, folder in (("hf", hf), ("r2", web)):
        sizes = [p.stat().st_size for p in folder.iterdir()]
        if report[key] != {
            "bytes": sum(sizes),
            "objects": len(sizes),
            "largest": max(sizes),
        }:
            raise ValueError((payer, key, sum(sizes), len(sizes)))
    providers = read("providers")
    if providers != {
        str(r[0]): list(r[1:])
        for r in db.execute(f"from '{hf}/providers.parquet'").fetchall()
    }:
        raise ValueError("provider mismatch")
    networks = read("networks")
    if networks != [
        list(r)
        for r in db.execute(f"from '{hf}/networks.parquet' order by net").fetchall()
    ]:
        raise ValueError("network mismatch")
    valid = sum(1 << r[0] for r in networks)
    routes = {
        r: int(mask, 16)
        for r, mask in db.execute(f"from '{hf}/routes.parquet'").fetchall()
    }
    if any(not m or m & ~valid for m in routes.values()):
        raise ValueError("invalid route")
    query = f"""select code,route,provider_id,basis,role,modifier,cents,county
                from '{hf}/prices.parquet' order by code,route,provider_id,basis,role,modifier"""
    codes = []
    physical = logical = 0
    for code, rows in groupby(stream(db, query), lambda r: r[0]):
        if not BILLING.fullmatch(code) or code.startswith("D"):
            raise ValueError(code)
        codes.append(code)
        masks, items = read(code)
        masks = [int(m, 16) for m in masks]
        seen = {}
        for (_, route, pid, basis, role, modifier, cents, county), item in zip(
            rows, items, strict=True
        ):
            mask = routes[route]
            key = (pid, basis, role, modifier)
            if (
                item[1:] != [pid, basis, role, modifier, cents]
                or masks[item[0]] != mask
                or providers[str(pid)][0] != county
                or cents < 20
                or seen.get(key, 0) & mask
            ):
                raise ValueError((payer, code, pid, route))
            seen[key] = seen.get(key, 0) | mask
            physical += 1
            logical += mask.bit_count()
    if (
        codes != read("codes")
        or physical != report["physical"]
        or logical != report["logical"]
    ):
        raise ValueError("row totals")
    print(payer, physical, logical, flush=True)
    return report, set(codes)


def main():
    reports = {}
    codes = set()
    with connect() as db:
        for payer in REVS:
            report, keys = verify(db, payer)
            reports[payer] = report
            codes.update(keys)
    shutil.copyfile("docs/wa-rc-providers-card.md", OUT / "hf/README.md")
    summary = {"payers": reports, "unique_codes": len(codes), "revisions": REVS}
    for field in ("physical", "logical", "source"):
        summary[field] = sum(r[field] for r in reports.values())
    with (OUT / "SHA256SUMS").open("w") as checks:
        for name in ("hf", "r2"):
            files = sorted(p for p in (OUT / name).rglob("*") if p.is_file())
            for path in files:
                with path.open("rb") as f:
                    print(
                        hashlib.file_digest(f, "sha256").hexdigest(),
                        path.relative_to(OUT),
                        file=checks,
                    )
            summary[name] = {
                "bytes": sum(p.stat().st_size for p in files),
                "objects": len(files),
                "largest": max(p.stat().st_size for p in files),
            }
    print(summary)
    (OUT / "report.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
