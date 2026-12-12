"""Extract King County listings from CHPW Cascade Select PDFs using Poppler."""

from datetime import datetime
import re
import subprocess


def updated(pdf):
    text = subprocess.check_output(["pdftotext", "-f", "1", "-l", "4", pdf, "-"], text=True)
    match = re.search(r"directory was updated on\s+(\d+/\d+/\d{4})", text, re.I)
    if not match:
        raise ValueError("Missing CHPW directory update date")
    return datetime.strptime(match[1], "%m/%d/%Y").date().isoformat()


def extract(pdf):
    # Read down each column. Some addresses and names wrap across columns or pages.
    columns = []
    for x in (35, 223, 411):
        text = subprocess.check_output(
            ["pdftotext", "-layout", "-x", str(x), "-y", "30", "-W", "188", "-H", "718", pdf, "-"],
            text=True,
        )
        columns.append(text.split("\f"))
    active = False
    pending = []
    rows = []
    for page, parts in enumerate(zip(*columns, strict=True), 1):
        if page < 15:  # skip table of contents
            continue
        for part in parts:
            for line in part.splitlines():
                line = line.strip()
                if line == "KING COUNTY":
                    active = True
                    pending = []
                elif active and line == "KITSAP COUNTY":
                    if not rows:
                        raise ValueError("No King County locations found")
                    return list(dict.fromkeys(rows))
                elif line and active:
                    if re.fullmatch(r"\(\d{3}\)\d{3}-\d{4}", line):
                        city, zipcode = pending.pop().split(", WA ")
                        if pending[0] == city:
                            pending.pop(0)
                        street = next(i for i, value in enumerate(pending) if re.match(r"^\d+ ", value))
                        name = " ".join(pending[:street]).rstrip(" *")
                        address = " ".join(pending[street:])
                        if not name or not re.fullmatch(r"98\d{3}", zipcode):
                            raise ValueError((name, address, city, zipcode))
                        row = (name, address, city, zipcode, page, pending[street - 1].endswith("*"))
                        rows.append((*row, re.sub(r"\D", "", line)))
                        pending = []
                    else:
                        pending.append(line)
    raise ValueError("Could not locate King County directory boundaries")
