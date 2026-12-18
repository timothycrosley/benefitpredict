"""Build local hospital, assistance and practice evidence from public sources."""
import argparse
import csv
import html
import json
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
from xml.etree import ElementTree
from zipfile import ZipFile

import httpx

from benefitpredict.regions.wa import wa_data_root

DATA = wa_data_root() / "king/data"
CMS = "https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items?show-reference-ids=true"
HRSA = "https://data.hrsa.gov/DataDownload/DD_Files/Health_Center_Service_Delivery_and_LookAlike_Sites.csv"
DOH = "https://doh.wa.gov"
BASE = DOH + "/data-and-statistical-reports/healthcare-washington/hospital-and-patient-data/"
FEES = BASE + "hospital-financial-data/hospital-facility-fees"
# Reviewed CMS certification number -> WA license and exact policy table name.
# Additional facilities remain unlinked until reviewed. Separate from TiC group names.
LINKS = {
    "500005": (10, "Virginia Mason Medical Center"),
    "500008": (128, "UW Medicine/UW Medical Center"),
    "500011": (126, "Virginia Mason Franciscan Health St. Anne Hospital"),
    "500015": (183, "MultiCare Auburn Medical Center"),
    "500025": (3, "Providence Swedish Medical Center"),
    "500027": (1, "Providence Swedish Medical Center"),
    "500051": (131, "Overlake Hospital Medical Center"),
    "500052": (20, "Kaiser Permanente Seattle Capitol Hill Medical Center"),
    "500064": (29, "UW Medicine/Harborview Medical Center"),
    "500088": (155, "Valley Medical Center & Clinics"),
    "500124": (164, "EvergreenHealth Medical Center"),
    "500138": (204, "Fred Hutch Cancer Center"),
    "500141": (201, "Virginia Mason Franciscan Health St. Francis Hospital"),
    "500152": (210, "Providence Swedish Issaquah"),
    "500154": (212, "MultiCare Covington Medical Center"),
    "501335": (35, "Virginia Mason Franciscan Health St. Elizabeth Hospital"),
    "501338": (195, "Snoqualmie Valley Hospital"),
    "503300": (14, "Seattle Children's Hospital"),
    "504002": (904, "Fairfax Behavioral Health Kirkland"),
    "504009": (919, "Navos Behavioral Health Hospital"),
}
ASSISTANCE = {
    131: "https://www.overlakehospital.org/visit/billing-insurance/financial-assistance",
    155: "https://www.valleymed.org/patients--visitors/billing-and-insurance/financial-help--options/financial-assistance-program",
    204: "https://www.fredhutch.org/en/patient-care/patient-services/insurance-and-billing/financial-assistance.html",
    14: "https://www.seattlechildrens.org/clinics/paying-for-care/financial-assistance",
    **dict.fromkeys([1, 3, 210], "https://www.swedish.org/patients-and-visitors/billing-and-financial-assistance/financial-assistance"),
    **dict.fromkeys([10, 35, 126, 201], "https://www.vmfh.org/billing-insurance/financial-assistance-discounts"),
}
MEASURES = {
    "dgck-syfz": ("H_STAR_RATING", "survey"),
    "77hc-ibv8": ("HAI_6_SIR", "infection"),
    "ynj2-r877": ("PSI_90", "safety"),
}


def download(folder, name, url):
    path = folder / name
    if path.exists():
        return path
    if urlparse(url).hostname not in {"data.cms.gov", "data.hrsa.gov", "doh.wa.gov"}:
        raise ValueError(url)
    print(f"Downloading {name}", flush=True)
    tmp = path.with_suffix(".part")
    with httpx.stream("GET", url, timeout=120, follow_redirects=True) as response:
        response.raise_for_status()
        with tmp.open("wb") as out:
            for data in response.iter_bytes(1024 * 256):
                out.write(data)
                if out.tell() > (1_400_000_000 if name == "clinicians.csv" else 300_000_000):
                    raise ValueError(f"Unexpectedly large {name}")
    tmp.replace(path)
    return path


def cms_file(folder, meta, key, name):
    return download(folder, name, meta[key]["distribution"][0]["data"]["downloadURL"])


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def tiers(path):
    text = subprocess.check_output(["pdftotext", "-layout", str(path), "-"], text=True)
    columns = text.splitlines()[2]
    divider = columns.rindex("License No.")
    result = {}
    for line in text.splitlines():
        for tier, column in enumerate([line[:divider], line[divider:]], 1):
            match = re.match(r"\s*(\d{1,3})\s+(\S.*)", column)
            if match:
                number = int(match[1])
                if number in result:
                    raise ValueError("Duplicate license in state tier table")
                result[number] = tier
    if result.get(131) != 1 or result.get(204) != 2:
        raise ValueError("Review tier layout or care tier changes")
    return re.search(r"DOH 346-149\s+(\w+ \d{4})", text)[1], result


def policies(page):
    result = {}
    for row in re.split(r"<tr\b[^>]*>", page):
        name = re.search(r"<td[^>]*>([^<]+)", row)
        link = re.search(r'href="(/sites/[^"]+\.pdf)"[^>]*>\s*Charity Care', row)
        if name and link:
            result[html.unescape(name[1]).strip()] = DOH + link[1]
    return result


def fee_counts(path):
    # Sections a/b of the first worksheet. Other sheets can repeat the reporting form.
    with ZipFile(path) as z:
        if sum(f.file_size for f in z.infolist()) > 30_000_000:
            raise ValueError("Unexpected workbook size")
        def xml(name):
            return ElementTree.fromstring(z.read("xl/" + name + ".xml"))
        strings = ["".join(node.itertext()) for node in xml("sharedStrings")] if "xl/sharedStrings.xml" in z.namelist() else []
        counts = {}
        for row in xml("worksheets/sheet1").findall(".//{*}row"):
            cells = {}
            for cell in row.findall("{*}c"):
                value = cell.findtext("{*}v")
                if value is not None:
                    cells[cell.get("r").rstrip("0123456789")] = strings[int(value)] if cell.get("t") == "s" else value
            if cells.get("A") in ("a", "b") and "G" in cells:
                key = cells["A"]
                if ("clinic" if key == "a" else "visit") not in cells.get("B", "").lower():
                    raise ValueError(f"Changed facility fee form {path.name}")
                counts[key] = int(cells["G"])
    if counts["a"] < 0 or counts["b"] < 0:
        raise ValueError(path)
    return counts["a"], counts["b"]


def fee_reports(folder, licenses=None):
    index = download(folder, "fees.html", FEES).read_text()
    years = sorted(set(re.findall(r"/(20\d\d)-facility-fees", index)), reverse=True)
    result = {}
    local = {number for number, _ in LINKS.values()} if licenses is None else licenses
    for year in years:
        if year < "2024":
            break
        page = download(folder, "f"+year, f"{FEES}/{year}-facility-fees").read_text()
        for href, license_id in re.findall(r'href="(/sites/[^"]+/FF(\d+)-'+year+r'\.xlsx)"', page):
            number = int(license_id)
            if number in result or number not in local:
                continue
            path = download(folder, href.split("/")[-1], DOH + href)
            count, visits = fee_counts(path)
            result[number] = dict(year=year, clinics=count, visits=visits, source=DOH+href)
    if len(result) < 8:
        raise ValueError("Missing previously available fee reports")
    return result


def health_centers(path):
    rows = []
    dates = set()
    for r in csv_rows(path):
        if r["State and County Federal Information Processing Standard Code"] != "53033" or r["Site Status Description"] != "Active":
            continue
        dates.add(datetime.strptime(r["Data Warehouse Record Create Date"], "%m/%d/%Y").date().isoformat())
        rows.append(dict(name=r["Site Name"], city=r["Site City"], address=r["Site Address"], zip=r["Site Postal Code"][:5],
                         phone=r["Site Telephone Number"], setting=r["Health Center Service Delivery Site Location Setting Description"],
                         type=r["Health Center Location Type Description"]))
    if len(rows) < 100 or len(dates) != 1:
        raise ValueError("Check HRSA directory scope and dates")
    return dates.pop(), sorted(rows, key=lambda r: (r["type"] != "Permanent", r["setting"] != "Freestanding", r["city"], r["name"]))


def add_measures(folder, meta, hospitals):
    for dataset, (code, label) in MEASURES.items():
        path = cms_file(folder, meta, dataset, dataset+".csv")
        for r in csv_rows(path):
            h = hospitals.get(r["Facility ID"])
            if h is None or (r.get("Measure ID") or r.get("HCAHPS Measure ID")) != code:
                continue
            value = r.get("Patient Survey Star Rating") or r.get("Compared to National")
            if value and value not in ("Not Available", "Not Applicable", "N/A"):
                h[label] = dict(value=value, start=r["Start Date"], end=r["End Date"], source=dataset)
        if not any(label in h for h in hospitals.values()):
            raise ValueError(f"No local {label} data")


def build(folder, meta):
    tier_url = DOH + "/sites/default/files/2022-10/HospitalTierListing.pdf"
    tier_date, tier_map = tiers(download(folder, "tier.pdf", tier_url))
    policy = policies(download(folder, "policies", BASE+"hospital-policies").read_text())
    fees = fee_reports(folder)
    hospitals = {}
    for r in csv_rows(cms_file(folder, meta, "xubh-q36u", "hospital.csv")):
        if r["State"] != "WA" or r["County/Parish"].upper() != "KING":
            continue
        ccn = r["Facility ID"]
        if ccn in hospitals or not re.fullmatch(r"50[A-Z0-9]{4}", ccn):
            raise ValueError("Duplicate or unexpected hospital identifier")
        stars = r["Hospital overall rating"]
        h = dict(name=r["Facility Name"].title(), address=r["Address"].title(), city=r["City/Town"].title(), zip=r["ZIP Code"],
                 stars=int(stars) if stars in ("1", "2", "3", "4", "5") else None,
                 birth=r["Meets criteria for birthing friendly designation"] == "Y")
        h["address"] = re.sub(r"(?<=\d)(Th|St|Nd|Rd)\b", lambda m: m[0].lower(), h["address"])
        h["address"] = re.sub(r"\b(N[ew]|S[ew])\b", lambda m: m[0].upper(), h["address"])
        h["name"] = h["name"].replace("Children'S", "Children's").replace("Multicare", "MultiCare").replace("Evergreenhealth", "EvergreenHealth").replace("Va ", "VA ").replace("Bhc ", "BHC ").replace("University Of Washington Medical Ctr", "University of Washington Medical Center")
        if ccn in LINKS:
            number, name = LINKS[ccn]
            expected = 2 if number in (20, 204, 195, 904) else 1
            if tier_map[number] != expected:
                raise ValueError(f"Review tier for license {number} before updating")
            h.update(license=number, policy=policy[name], tier=tier_map[number], fees=fees.get(number), apply=ASSISTANCE.get(number))
            if ccn == "500011":
                h["name"] = "St. Anne Hospital (Highline)"
            if ccn == "500027":
                h["name"] = "Swedish Medical Center · First Hill"
        hospitals[ccn] = h
    if LINKS.keys() - hospitals.keys():
        raise ValueError("Review changed hospital identifiers")
    add_measures(folder, meta, hospitals)
    date, centers = health_centers(download(folder, "centers.csv", HRSA))
    return dict(hospitals=hospitals, centers=centers, centersDate=date, tierDate=tier_date, tierSource=tier_url,
                releases={key: meta[key]["released"] for key in ["xubh-q36u", *MEASURES]})


def practices(folder, meta, out=DATA):
    # Never publish residential addresses, phone numbers or a Medicare-derived network flag.
    allowed = {str(d[0]) for d in json.loads((out / "doctors.json").read_text())["doctors"]}
    zips = json.loads((out / "zips.json").read_text())
    practices = {}
    for r in csv_rows(cms_file(folder, meta, "mj5m-pzi6", "clinicians.csv")):
        if r["State"] != "WA" or r["NPI"] not in allowed or r["ZIP Code"][:5] not in zips:
            continue
        record = [r["pri_spec"].title(), r["City/Town"].title()]
        practices.setdefault(r["NPI"], set()).add(tuple(record))
    if len(practices) < 5000:
        raise ValueError("Review clinician matches")
    return {"released": meta["mj5m-pzi6"]["released"], "people": {k: sorted(v) for k,v in sorted(practices.items())}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="Reuse a single source snapshot, for local testing only")
    parser.add_argument("--out", type=Path, default=DATA)
    parser.add_argument("--clinicians", action="store_true", help="Also stream the national clinician file")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        folder = args.cache or Path(temp)
        folder.mkdir(exist_ok=True, parents=True)
        meta = {d["identifier"]: d for d in json.loads(download(folder,"cmsmetadata",CMS).read_text())}
        results = {"community": build(folder, meta)}
        if args.clinicians:
            results["practices"] = practices(folder, meta)
        args.out.mkdir(parents=True, exist_ok=True)
        for name, result in results.items():
            path = args.out / (name+".json")
            path.with_suffix(".tmp").write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
            path.with_suffix(".tmp").replace(path)


if __name__ == "__main__":
    main()
