"""Build the homepage companion of a verified marketplace or WA price release."""

import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.request import Request, urlopen
from zipfile import ZipFile

from scripts import care_labels, care_publish as publish, care_ranges, national_home
from scripts.broad_web import WEB
from scripts.national_breadth import STAGE, WORK
from scripts.national_release import hashfile
from scripts.wa_storage import data_directory, reservation

DENY = Path("build/hf-wa/deny.json")
CMS = Path("build/cms.zip")
TABLES = ("prices.parquet", "providers.parquet", "plans.parquet")


def ensure_input(path, url, digest):
    """Fill missing small public caches on approved uploads. Never replace stale inputs."""
    if path.exists():
        if hashfile(path) != digest:
            raise ValueError(f"Unexpected release input {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent) as tmp:
        with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as response:
            data = response.read(16_000_001)
        if len(data) > 16_000_000 or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected public input for {path}")
        tmp.write(data)
        tmp.flush()
        path.hardlink_to(tmp.name)


def wa_source(folder, index):
    return dict(tables={key: hashfile(folder / key) for key in TABLES}, index=hashfile(index))


def verify_wa(website, export):
    """Require the exact archive used by the checked WA Parquet export."""
    archive = website.parent / "WA.zip"
    report = json.loads((export / "verify.json").read_bytes())
    folder = export / "upload/WA"
    index = website / "index.json.gz"
    if (report["checks"] != "passed" or report["archive"] != hashfile(archive)
            or report["tables"] != wa_source(folder, index)["tables"]):
        raise ValueError("WA export does not match the verified website archive")
    with ZipFile(archive) as z:
        names = set(z.namelist()) - {"bp.py", "README.md"}
        if names != {p.relative_to(website).as_posix() for p in website.rglob("*") if p.is_file()}:
            raise ValueError("WA website inventory mismatch")
        for name in names:
            if z.read(name) != (website / name).read_bytes():
                raise ValueError("WA website changed: " + name)
    return folder, index


def build(stage, source, wa, index):
    care_ranges.build(wa, STAGE, stage)
    care_labels.build(WEB, index, CMS, DENY, stage / "US")
    stats = json.loads((stage / "stats.json").read_bytes())
    totals = json.loads((stage / "US/all.json").read_bytes())
    stats.update(total=sum(k["US"]["count"] for k in totals.values()),
                 negotiated=totals["negotiated"]["US"]["count"],
                 indexed=len(json.loads((stage / "US/LABELS.json").read_bytes())["codes"]))
    if stats["indexed"] > stats["codes"] or not stats["negotiated"]:
        raise ValueError("Invalid homepage totals")
    files = publish.inventory(stage / "US")
    if not set(publish.SAMPLES) <= files.keys():
        raise ValueError("Required homepage samples missing")
    metadata = dict(source, stats=stats)
    entries, raw = publish.manifest(files, metadata)
    digest = hashlib.sha256(raw).hexdigest()
    pin = dict(metadata, version="care-" + digest, digest=digest)
    return pin, files, entries, raw


def refresh(body, *, washington=None):
    """Only called by approved full uploads. Keep partial state uploads independent."""
    from scripts.broad_verify import candidate

    if not __debug__:
        raise RuntimeError("Care range validation requires Python assertions")
    with reservation(160_000_000_000, packaging=True) as volume:
        current = publish.active()
        if candidate() != body:
            raise ValueError("Marketplace audit mismatch")
        bundle = hashlib.sha256(body).hexdigest()
        if washington:
            version, website, export = washington
            if current["bundle"] != bundle:
                raise ValueError("WA requires the active marketplace release")
            wa, index = verify_wa(website, export)
        else:
            version = current["wa"]
            wa, index = WORK / "published-WA", Path("build/codes/index.json.gz")
            ensure_input(index, f"https://data.benefitpredict.org/releases/{version}/WA/index.json.gz",
                         current["index"])
        source = dict(bundle=bundle, wa=version, **wa_source(wa, index))
        if version == current["wa"] and any(current[k] != source[k] for k in ("tables", "index")):
            raise ValueError("Washington inputs changed under an existing version")
        if all(current[k] == v for k, v in source.items()):
            publish.check_public(current)
            return current
        ensure_input(CMS, care_labels.CMS, care_labels.SHA)
        if not DENY.stat().st_size:
            raise ValueError("Missing or invalid labeling inputs")
        directory = data_directory(volume / "staging/care-refresh")
        with TemporaryDirectory(dir=directory) as tmp:
            pin, files, entries, raw = build(Path(tmp) / "candidate", source, wa, index)
            if candidate() != body or wa_source(wa, index) != dict(tables=source["tables"], index=source["index"]):
                raise ValueError("Pricing inputs changed during homepage build")
            publish.upload(files, entries, raw, pin["version"])
            publish.check_public(pin)
            return pin


def record(pin):
    """Stage the verified pin and rendered homepage for the normal website review."""
    page = national_home.ROOT / "site/index.html"
    html = national_home.render(page.read_text(), pin)
    publish.PIN.write_text(json.dumps(pin, indent=2, sort_keys=True) + "\n")
    page.write_text(html)
    print("Verified homepage release", pin["version"], flush=True)
