"""Direct Maine HPHC variant IDs and enrollment clauses, never confirmed sales."""

import json
import re
import subprocess
from collections import Counter
from pathlib import Path

from scripts.discovery_hphc import FILES, HOST
from scripts.discovery_rates import digest, require
from scripts.wa_storage import ROOT

HERE = Path("build/discovery-hphc")
BASE = ROOT / "raw/national-coverage/me2027-hphc-base"
LIMITED = BASE.with_name("me2027-hphc")
MANUALS = BASE.with_name("me2027-manuals")
GRID = HERE / "crosswalk.json"
CAT = HERE / "catalog.html"
PINS = {
    GRID: "17a0c4ebead121fb0ed8a7396d0bdb70b37d25348e6c7b7027e78dc937d8d235",
    CAT: FILES["catalog.html"][1],
    BASE
    / "attempts.jsonl": "117ba6abce2957bb6c168c3f6b9a5caebd10b276f3a0942b5f64d97e561d42c1",
    LIMITED
    / "attempts.jsonl": "a9594d7c1bece3c73d4cc42378805eaa0da1c105d4137cca4b424a2260d468cc",
    MANUALS
    / "attempts.jsonl": "6c08877c61e7a45e6752cd10da1c1a1ab20c52f2e4093bfcd1232b04f9d656e7",
}
SIX = ["23003", "23009", "23019", "23021", "23025", "23029"]


def text(path, first=False):
    options = ["-f", "1", "-l", "1"] if first else []
    return subprocess.check_output(
        ["pdftotext", "-layout", *options, str(path), "-"], text=True
    )


def footer(first, suffix):
    flat = " ".join(first.split())
    require("Coverage Period: 01/01/2027 - 12/31/2027" in flat, "Wrong year")
    forms = re.findall(r"Form No: (306[67]) _IND_(96667ME\d{7}-\d\d)\b", flat)
    require(len(forms) == 1 and forms[0][1].endswith(suffix), "Variant mismatch")
    form, variant = forms[0]
    ((md, rx, vs),) = re.findall(r"(MD\d{10}), (RX\d{10}), (VS\d{10})", flat)
    (pd,) = re.findall(
        r"www\.harvardpilgrim\.org/public/eoc\?pdid=(PD\d{10})&year=2027", flat
    )
    return {
        "form": form,
        "variant": variant,
        "medical": md,
        "rx": rx,
        "vision": vs,
        "pd": pd,
    }


def clauses(body):
    p = body.split("\f")
    require(
        "EFFECTIVE DATE: 01/01/2027" in " ".join(p[0].split()) and "MAINE" in p[0],
        "Contract year",
    )
    if "Aroostook, Penobscot, Piscataquis, Somerset, Washington, and Hancock." in p[24]:
        require("may add or delete counties" in p[24], "Amendment language")
        kind, d, e = "six named counties", 25, 69
    elif (
        "The Enrollment Area includes the states of" in p[24]
        and "Maine, Massachusetts" in p[24]
    ):
        kind, d, e = "state named", 25, 70
    else:
        require(
            "The geographic area where Plan Providers are available" in p[25],
            "Unknown enrollment area",
        )
        kind, d, e = "provider defined", 26, 70
    eligibility = " ".join(
        " ".join(line[:56].split()) for line in p[e - 1].splitlines()
    )
    require(
        "be a resident of Maine" in eligibility
        and "maintain a permanent residence within the Enrollment Area for at least nine months of the year"
        in eligibility,
        "Residence clause drift",
    )
    require(
        "enroll directly through CoverME" in p[e + 1]
        and re.search("outside the (HPHC )?Enrollment Area", p[e + 3]),
        "Marketplace clause drift",
    )
    return {
        "scope": kind,
        "named_fips": SIX if d == 25 and e == 69 else [],
        "definition_page": d,
        "residence_page": e,
        "coverme_page": e + 2,
        "relocation_page": e + 4,
    }


def review():
    require(all(digest(p) == h for p, h in PINS.items()), "Source drift")
    grid = json.loads(GRID.read_bytes())["documents"]
    logs = {}
    for folder in (BASE, LIMITED, MANUALS):
        for line in (folder / "attempts.jsonl").read_text().splitlines():
            row = json.loads(line)
            logs[folder / row["file"]] = row

    def verify(path, url):
        r = logs[path]
        require(
            r["status"] == 200
            and r["url"] == r["final"] == url
            and digest(path) == r["sha256"],
            "Receipt mismatch",
        )
        return {"path": str(path), "url": url, "sha256": r["sha256"]}

    contracts = {}
    variants = {}
    for f in sorted(logs):
        if f.parent not in (BASE, LIMITED) or not re.fullmatch(r"\d+\.pdf", f.name):
            continue
        doc = f.stem
        base = f.parent == BASE
        url = HOST + f"/plan-document/{doc}/sbc?effective_date=2027-01-01"
        sbc = verify(f, url)
        rec = footer(text(f, True), "-01" if base else "-03")
        key = rec["variant"]
        plan = grid[key[:-3] + "-01"]
        require(key not in variants, "Duplicate variant")
        if base:
            require(
                plan["sbc"] == url
                and all(plan[k] == rec[k] for k in ("medical", "rx")),
                "Grid mismatch",
            )
        else:
            before, after = CAT.read_text().split(f'id="plan-document-{doc}"')
            section = " ".join(
                before.rsplit('<th class="label-cell">', 1)[-1]
                .split("</th>")[0]
                .split()
            )
            require(
                section.endswith("On EXCHANGE without dental - AI/AN - Limited")
                and rec["medical"] in after.split("</tr>")[0],
                "Limited designation mismatch",
            )
        rec.update(sbc=sbc, plan=plan["hios_id"], name=plan["name"], enrollment=None)
        if base or MANUALS / f.name in logs:
            link = (
                BASE / f"{doc}.html"
                if base
                else (
                    LIMITED / "eoc-46981.html"
                    if doc == "46981"
                    else MANUALS / f"{doc}.html"
                )
            )
            pd = rec["pd"]
            rec["link"] = verify(link, HOST + f"/public/eoc?pdid={pd}&year=2027")
            route = f"/api/eocDocument/handbook/year/2027/{pd}.pdf"
            require(f'href="{route}"' in link.read_text(), "Handbook path mismatch")
            guide = BASE / f"guide-{doc}.pdf" if base else MANUALS / f.name
            rec["handbook"] = verify(guide, HOST + route)
            sha = rec["handbook"]["sha256"]
            if sha not in contracts:
                contracts[sha] = clauses(text(guide))
            rec["enrollment"] = contracts[sha]
        variants[key] = rec
    require(
        len(variants) == 24
        and len(contracts) == 3
        and Counter(v["plan"] for v in variants.values())
        == {k[:-3]: 2 for k in grid if k.endswith("-01")},
        "Incomplete variants",
    )
    require(
        sum(v["enrollment"] is not None for v in variants.values()) == 15
        and sum(
            len(v["enrollment"]["named_fips"])
            for v in variants.values()
            if v["enrollment"] and v["variant"].endswith("-01")
        )
        == 30,
        "Geography controls",
    )
    return {
        "sha256": {str(p): h for p, h in PINS.items()},
        "variants": variants,
        "verified_offers": 0,
        "scope": "Enrollment clauses only. Require Maine residency and permanent residence in the applicable enrollment area at least nine months each year. Subject to changes and other eligibility terms. No sales, ZIP or premium evidence.",
    }


if __name__ == "__main__":
    (HERE / "enrollment.json").write_text(
        json.dumps(review(), sort_keys=True, indent=2) + "\n"
    )
