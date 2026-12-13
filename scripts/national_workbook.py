"""Read single-table state workbooks with Excel shared strings."""

from xml.etree import ElementTree as ET
from zipfile import ZipFile


def workbook(path, sheet=1, expected=None):
    with ZipFile(path) as book:
        strings = [
            "".join(s.itertext())
            for s in ET.fromstring(book.read("xl/sharedStrings.xml"))
        ]
        if expected:
            assert any(expected in s for s in strings)
        for row in ET.fromstring(book.read(f"xl/worksheets/sheet{sheet}.xml")).findall(
            ".//{*}row"
        ):
            result = {}
            for c in row:
                v = c.findtext("{*}v")
                if v is not None:
                    result[c.get("r").rstrip("0123456789")] = (
                        strings[int(v)].strip() if c.get("t") == "s" else v
                    )
            yield result
