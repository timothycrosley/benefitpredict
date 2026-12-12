"""Read the individual medical claims worksheet and the CMS issuer file index."""

import io
from xml.etree import ElementTree as ET
from zipfile import ZipFile


def worksheet(file, sheet):
    with ZipFile(file) as outer:
        (name,) = [n for n in outer.namelist() if n.endswith(".xlsx")]
        with ZipFile(io.BytesIO(outer.read(name))) as x:
            ss = [
                "".join(s.itertext())
                for s in ET.fromstring(x.read("xl/sharedStrings.xml"))
            ]
            with x.open(f"xl/worksheets/sheet{sheet}.xml") as xml:
                for _, row in ET.iterparse(xml):
                    if not row.tag.endswith("}row"):
                        continue
                    values = {}
                    for cell in row.findall("{*}c"):
                        v = cell.findtext("{*}v")
                        if v is not None:
                            values[cell.get("r").rstrip("0123456789")] = (
                                ss[int(v)] if cell.get("t") == "s" else v
                            )
                    row.clear()
                    yield values


def claims(cache):
    records = worksheet(cache / "transparency-in-coverage-puf.zip", 2)
    next(records)
    next(records)
    header = next(records)
    assert (
        header["O"] == "Issuer_Claims_Received_In_Network"
        and header["P"] == "Issuer_Claims_Denied_In_Network"
    )
    assert (
        header["W"] == "Issuer_Internal_Appeals_Claims_Filed"
        and header["X"] == "Issuer_Number_Internal_Appeals_Claims_Overturned"
    )
    assert (
        header["AB"] == "Issuer_External_Appeals_Claims_Filed"
        and header["AC"] == "Issuer_Number_External_Appeals_Claims_Overturned"
    )
    result = {}
    for r in records:
        if not r.get("H") or r.get("A") != "Individual":
            continue
        info = {}
        if r.get("L", "").startswith(("https://", "http://")):
            info["policy"] = r["L"]
        for label, k, v in [
            ("denied", "O", "P"),
            ("internal", "W", "X"),
            ("external", "AB", "AC"),
        ]:
            if (
                r.get(k, "").isdigit()
                and r.get(v, "").isdigit()
                and 0 <= int(r[v]) <= int(r[k])
                and int(r[k]) > 0
            ):
                info[label] = [int(r[v]), int(r[k])]
        if info:
            result[r["H"]] = info
    return result
