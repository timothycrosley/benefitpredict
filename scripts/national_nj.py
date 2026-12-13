"""Extract NJ's separate individual premium table without inferring plan IDs."""

import argparse
import json
import re
import subprocess
import urllib.request
from pathlib import Path

SOURCE = "https://www.nj.gov/dobi/division_insurance/ihcseh/ihcrates2027.pdf"
OUT = Path(__file__).resolve().parents[1] / "site/us/data/nj-rates.json"


def build(path):
    text = subprocess.run(
        ["pdftotext", "-layout", str(path), "-"],
        capture_output=True,
        check=True,
        encoding="utf8",
    ).stdout
    assert "2027 New Jersey Individual Health Benefits Plans and Rates" in text
    plans = []
    factors = {}
    for line in text.splitlines():
        age = re.match(
            r"\s*(\d+|0-14)\s+(\d\.\d{3})(?:\s+(\d+)[+]?\s+(\d\.\d{3}))?", line
        )
        if age:
            a, v, b, w = age.groups()
            if a.isdigit():
                factors[int(a)] = round(float(v) * 1000)
            if b:
                factors[int(b)] = round(float(w) * 1000)
        if not re.search(r"\sC\s+M(?:\s|$)", line) or re.search(
            r"off.exchange", line, re.IGNORECASE
        ):
            continue
        row = re.fullmatch(
            r"\s*(Gold|Silver|Bronze|Catastrophic)\s+(.+?)\s+EPO\s+\$([\d,]+\.\d\d)\s+(.+?)(?:\s{2,}(7))?(?:\s{2,}(8))?\s+C\s+M(?:\s+.*)?",
            line,
        )
        if not row:
            raise ValueError(line)
        metal, company, base, name, hsa, limited = row.groups()
        plans.append(
            [
                company.split()[0],
                metal,
                name,
                round(float(base.replace(",", "")) * 100),
                bool(hsa),
                bool(limited),
            ]
        )
    assert len(plans) == 40 and sum(p[-1] for p in plans) == 15
    return {
        "source": SOURCE,
        "plans": plans,
        "factors": [factors[i] for i in range(18, 65)],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    path = args.cache / "nj27.pdf"
    if not path.exists():
        with urllib.request.urlopen(SOURCE, timeout=120) as response:
            path.write_bytes(response.read())
    OUT.write_text(json.dumps(build(path), separators=(",", ":")) + "\n")
