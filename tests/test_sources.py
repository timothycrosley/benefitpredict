"""The public inventory must cover the actual distributed links and import lists."""

import json
import re
from pathlib import Path

from scripts.source_directory import OUT, ROOT, clean, guide


def test_all_published_references_are_indexed():
    data = json.loads((OUT / "directory.json").read_text())
    rows = data["rows"]
    urls = {row["url"] for row in rows}
    assert len(rows) == len(urls)
    assert all(clean(link) == link for link in urls)
    assert set(data["states"]) == {state for row in rows for state in row["states"]}
    assert all(
        row["topics"] and set(row["topics"]) <= data["uses"].keys() for row in rows
    )
    assert all((ROOT / row["ref"].split("#")[0]).is_file() for row in rows)
    assert all((ROOT / name).is_file() for name in data["methods"])
    for path in (ROOT / "site").rglob("*.json"):
        if OUT in path.parents:
            continue
        raw = path.read_bytes()
        if b"http" in raw:
            for url in set(re.findall(rb'"(https?://[^"]+)"', raw)):
                assert clean(url.decode()) in urls, path
    for path in Path("scripts").glob("national_*.txt"):
        for line in path.read_text().splitlines():
            if line.startswith("http"):
                assert clean(line) in urls, path


def test_data_transparency_guide():
    assert guide() in (OUT / "index.html").read_text()
    assert 'href="./sources/"' in (ROOT / "site/index.html").read_text()
    assert (
        clean("https://example.org/files/$0.pdf") == "https://example.org/files/$0.pdf"
    )
    for unsafe in [
        "javascript:example",
        "https://user:password@example.org",
        "https://files.example.org/?X-Amz-Signature=secret",
        "https://example.org/{key}",
    ]:
        assert clean(unsafe) is None
