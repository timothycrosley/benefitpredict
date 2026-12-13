"""Read verified standard 2026 Medica Minnesota summaries linked by Medica."""

import argparse
import hashlib
import json
import re
from pathlib import Path

import pdfplumber

if __package__:
    from .national_sbc import fetch
else:
    from national_sbc import fetch

ROOT = Path(__file__).resolve().parents[1] / "site/us"
DOCS = json.loads(Path(__file__).with_suffix(".json").read_bytes())
SERVICES = {
    "Primary care visit": "Primary care",
    "Specialist visit": "Specialist",
    "Urgent care": "Urgent care",
    "Emergency room care": "Emergency room",
    "Diagnostic test": "Lab tests",
    "Imaging (": "Imaging",
    "Preferred generic drugs": "Generic drugs",
    "Preferred brand, Non-preferred": "Preferred brand drugs",
    "Non-preferred brand, Non-preferred": "Non-preferred brand drugs",
}


def cost(text):
    if text == "No charge. Deductible does not apply.":
        return "No Charge"
    if match := re.fullmatch(
        r"(\$\d+) copay/(?:visit|prescription)\. Deductible does not apply\.", text
    ):
        return match[1]
    if match := re.fullmatch(r"(\d+%) coinsurance", text):
        return match[1] + " after deductible"
    raise ValueError(text)


def read(path, plan):
    benefits = {}
    pid = plan["id"]
    with pdfplumber.open(path, pages=[1, 2, 3, 4]) as pdf:
        text = " ".join(pdf.pages[0].extract_text().split())
        if "2026-" + pid + "-00" not in text or plan["name"] not in text:
            raise ValueError(pid)
        for key in ["ded", "max"]:
            n = plan[key][0]
            if f"${n:,} individual / ${n * 2:,} family" not in text:
                raise ValueError((key, pid))
        for page in pdf.pages[1:]:
            for table in page.extract_tables():
                for row in table:
                    if len(row) < 4 or not row[1]:
                        continue
                    name = " ".join(row[1].split())
                    for prefix, service in SERVICES.items():
                        if not name.startswith(prefix):
                            continue
                        price = " ".join(row[2].split())
                        if service == "Primary care":
                            price = re.split(
                                r" Retail health clinics:| Chiropractic care:",
                                price.removeprefix("Primary care: "),
                            )[0]
                        benefits[service] = cost(price)
    if set(benefits) != set(SERVICES.values()):
        raise ValueError((pid, benefits))
    benefits["X-rays"] = benefits["Lab tests"]
    return benefits


def build(cache):
    plans = {
        p["id"]: p
        for f in (ROOT / "data/MN").glob("*.json")
        for p in json.loads(f.read_bytes())["plans"]
    }
    designs = {}
    for pid, (url, digest) in DOCS.items():
        plan = plans[pid]
        path = fetch(cache / (pid + ".pdf"), url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(pid)
        designs[pid] = {
            "url": url,
            "ded": plan["ded"][0],
            "max": plan["max"][0],
            "benefits": read(path, plan),
        }
    return {"year": 2026, "medica": designs}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    data = build(parser.parse_args().cache)
    (ROOT / "standards/MN2026.json").write_text(
        json.dumps(data, separators=(",", ":")) + "\n"
    )
