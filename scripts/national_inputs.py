"""Prepare common public directories and geography for a new US snapshot."""

import argparse
import json
import re
from pathlib import Path
from zipfile import ZipFile

import httpx
from community import CMS, HRSA, cms_file, download
from national_places import pharmacies

from benefitpredict.regions.wa.king.fetch import ZCTA
from benefitpredict.regions.wa.king.registry import NPPES_PAGE
from benefitpredict.warehouse import download_mrf

CENSUS = "https://www2.census.gov/geo/"
AREAS = "tab20_zcta520_county20_natl.txt"
SHAPES = "cb_2025_us_county_500k.zip"


def prepare(cache):
    cache.mkdir(exist_ok=True, parents=True)
    download_mrf(CENSUS + "docs/maps-data/data/rel2020/zcta520/" + AREAS, cache / AREAS)
    download_mrf(CENSUS + "tiger/GENZ2025/shp/" + SHAPES, cache / SHAPES)
    folder = cache / "reference"
    with ZipFile(download_mrf(ZCTA, folder / "zcta.zip")) as z:
        (name,) = [n for n in z.namelist() if n.endswith(".txt")]
        (folder / "zcta.txt").write_bytes(z.read(name))
    registry = cache / "nppes/nppes.zip"
    if not registry.exists():
        page = httpx.get(
            NPPES_PAGE, timeout=60, follow_redirects=True
        ).raise_for_status()
        name = re.search(
            r"NPPES_Data_Dissemination_[A-Z][a-z]+_\d{4}_V2\.zip", page.text
        )[0]
        download_mrf("https://download.cms.gov/nppes/" + name, registry)
        (registry.parent / "source.txt").write_text(name + "\n")
    if not (cache / "pharmacies.csv").exists():
        pharmacies(registry, cache / "pharmacies.csv")
    metadata = {
        r["identifier"]: r
        for r in json.loads(download(cache, "cmsmetadata", CMS).read_bytes())
    }
    cms_file(cache, metadata, "mj5m-pzi6", "clinicians.csv")
    cms_file(cache, metadata, "xubh-q36u", "Hospital_General_Information_2.csv")
    download(cache, "centers.csv", HRSA)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    prepare(parser.parse_args().cache)
