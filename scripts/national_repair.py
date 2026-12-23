"""Quarantine ambiguous CareSource records from checksum-pinned archives."""

import json
from datetime import datetime
from zipfile import ZIP_DEFLATED, ZipFile

from benefitpredict.rate_inputs import members

GEORGIA = "4ae0e0b3121378b8000cdffb1397c91917c08f4919c9767ddf7d838904f150c7"


WISCONSIN = "8aef78c6221b4398e861cc756b6e4eeea5e94d0b972e24e0a264fa6eb1fadbdb"
CONFLICTS = {GEORGIA: [0, 0, 4, 0, 0], WISCONSIN: [0, 1, 0, 0, 0]}
# Carrier nonspecific archives contain an Ohio plan header. Never use
# these digests as evidence for a local plan, even after parsing succeeds.
UNATTRIBUTED = frozenset(
    {
        GEORGIA,
        WISCONSIN,
        "84d6b217ac35e0eb944d7d454d9748eef442b767d6596cc9b1f768d2a9ce87f3",
    }
)


class Pairs(list):
    """Retain repeated keys until their scope is known."""


def strict(obj):
    if isinstance(obj, Pairs):
        if len(dict(obj)) != len(obj):
            raise ValueError("Unreviewed repeated key")
        return {k: strict(v) for k, v in obj}
    if isinstance(obj, list):
        return [strict(v) for v in obj]
    return obj


def remove_conflicts(data):
    root = json.loads(data, object_pairs_hook=Pairs)
    if not isinstance(root, Pairs):
        raise TypeError("Unexpected root")
    document = {}
    removed = 0
    for key, value in root:
        if key in document:
            if (
                key == "last_updated_on"
                and datetime.strptime(value, "%m/%d/%Y").date().isoformat()
                == document[key]
            ):
                continue
            raise ValueError("Ambiguous root")
        if key != "in_networks":
            document[key] = strict(value)
            continue
        items = []
        for item in value:
            if not isinstance(item, Pairs) or len(dict(item)) != len(item):
                raise ValueError("Ambiguous item")
            rates = dict(item).get("negotiated_rates")
            if isinstance(rates, Pairs) and len(dict(rates)) != len(rates):
                expected = [
                    "negotiated_type",
                    "Price",
                    "expiration_date,",
                    "setting",
                    "service_code",
                    "billing_class",
                ]
                if [k for k, v in rates] != expected * 2:
                    raise ValueError("Unreviewed conflict")
                removed += 1
                continue
            items.append(strict(item))
        document[key] = items
    return document, removed


def repair_caresource(path, dest, digest):
    removed = []
    with ZipFile(dest, "w", compression=ZIP_DEFLATED, compresslevel=1) as z:
        for i, stream in enumerate(members(path)):
            data = stream.read(30_000_001)
            if len(data) > 30_000_000:
                raise ValueError("Unexpected member size")
            doc, count = remove_conflicts(data)
            removed.append(count)
            z.writestr(
                f"{i}.json", json.dumps(doc, allow_nan=False, separators=(",", ":"))
            )
    if removed != CONFLICTS[digest]:
        raise ValueError("Unexpected record count")


NORTHWEST = "9df99a05525239af9a9c72efac3309f5ecdd16650335f1d80f5abc388545657d"
SHORT_ROSTER = "277da3b7f94f86b794cf7c54d1f81e3ecfd38d097ee112d39973807d2d14053b"


def repair_northwest(path, dest, digest):
    """Only for the checksum-verified December documents."""
    import gzip
    import io
    import re
    from compression import zstd

    with gzip.open(dest, "wb", compresslevel=1) as output:
        if digest == SHORT_ROSTER:
            with zstd.open(path, "rb") as f:
                raw = f.read(70_000_001)
            if len(raw) != 68_541_573:
                raise ValueError("Unexpected roster file length")
            # Omit the entire incomplete NPI array, including the visible prefix.
            raw, n = re.subn(rb'"npi": \[[0-9, ]+\.\.\.\(69\)\]', b'"npi":[]', raw)
            if n != 1:
                raise ValueError("Unexpected roster abbreviation")
            output.write(raw)
        elif digest == NORTHWEST:
            # Invalid Windows punctuation and spaces occur only in free text.
            # Decode UTF-8 sequences normally, leaving every other byte intact.
            with ZipFile(path) as archive:
                (member,) = archive.infolist()
                with (
                    archive.open(member) as src,
                    io.TextIOWrapper(
                        src, encoding="utf8", errors="surrogateescape", newline=""
                    ) as text,
                ):
                    while chunk := text.read(1 << 20):
                        output.write(
                            chunk.replace("\udca0", " ")
                            .replace("\udc92", "’")
                            .encode("utf8")
                        )
        else:
            raise ValueError("Unreviewed file")


MODA_ID = {
    "d284fffca10de406dee5bf470d80e63c56dc9b68209069f96e17f23c7cc3a77e",
    "af9576329e729259f71a082891e2e39fde9a090ad5eb0024f69ffc5fc5a2062a",
    "430e1726927f9c9d351d2f28ac6693a14bba0823a9a74b59e0d35f905ccd92a7",
    "bf50ede32217ad6c76fe7e3e9b5dc6b14a4633368b5696c46d3750e2ba9b73bd",
    "92d16dc9672734c97defbd6aea726d6a11e40e7b242f623ef63bcc14098cfce7",
    "69f0a224c37fd17707a331060752e9ba1747a7a0f7f6efec6da750b0e8383880",
}
HAWAII = "09c77d49f09b7510cd33857551c341ba48107c380c4f6c453ec57d762eec3b6d"


def moda_encoding_error(error):
    """Preserve UTF-8. Accept a stray Windows byte only in an ignored text field."""
    import re

    if not isinstance(error, UnicodeDecodeError) or error.end != error.start + 1:
        raise error
    before = error.object[max(0, error.start - 4096) : error.start]
    if not re.search(rb'"(?:name|description)"\s*:\s*"(?:[^"\\]|\\.)*\Z', before):
        raise error
    return error.object[error.start : error.end].decode("cp1252"), error.end


def repair_moda(path, dest):
    import codecs
    from compression import zstd

    codecs.register_error("bp_moda_text", moda_encoding_error)
    decode = codecs.getincrementaldecoder("utf-8")("bp_moda_text")
    streams = members(path)
    src = next(streams)
    with zstd.open(dest, "wb", level=1) as output:
        while block := src.read(4 << 20):
            output.write(decode.decode(block).encode("utf-8"))
        output.write(decode.decode(b"", final=True).encode("utf-8"))
    if next(streams, None) is not None:
        raise ValueError("Unexpected additional member")
