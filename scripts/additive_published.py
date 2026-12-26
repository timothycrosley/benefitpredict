"""Check the pinned additions index and county objects without publishing anything.

--published checks one county per kind for Pages. Add --all before merging.
--local R2_ROOT checks every staged object referenced by the same index.
"""

import argparse
import gzip
import hashlib
import http.client
import io
import json
import re
from contextlib import closing
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "site"
HOST = "data.benefitpredict.org"
ORIGIN = "https://benefitpredict.org"
KINDS = {"catalog", "prices", "supplement"}
SHA = r"[a-f0-9]{64}"
INDEX_LIMIT = 8 * 1024 * 1024


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pin(file, name):
    matches = re.findall(
        rf"^export const {name} = '({SHA})';$", (SITE / file).read_text(), re.MULTILINE
    )
    require(len(matches) == 1, f"Missing or ambiguous {file} {name}")
    return matches[0]


def public_bytes(connection, path, size):
    connection.request(
        "GET", "/" + path, headers={"Origin": ORIGIN, "Accept-Encoding": "gzip"}
    )
    with connection.getresponse() as response:
        require(response.status == 200, f"{path} HTTP {response.status}")
        headers = response.headers
        require(
            headers.get_all("Access-Control-Allow-Origin") in ([ORIGIN], ["*"]),
            f"{path} CORS",
        )
        encoding = headers.get_all("Content-Encoding", [])
        limit = size if size is not None else INDEX_LIMIT
        body = response.read(limit + 1)
        require(len(body) <= limit, f"{path} too large")
        # Fetch transparently decodes HTTP gzip before verified() hashes the
        # bytes. The index hashes JSON, but the county digests hash gzip files.
        if size is None and encoding == ["gzip"]:
            with gzip.GzipFile(fileobj=io.BytesIO(body)) as stream:
                return stream.read(INDEX_LIMIT + 1)
        require(
            encoding in ([], ["identity"]),
            f"{path} unexpected HTTP encoding {encoding}",
        )
        return body


def verify(read, *, full):
    revision = pin("us/additions.mjs", "revision")
    require(
        revision == pin("guides/market.mjs", "additionsRevision"), "Client pin mismatch"
    )
    parent = pin("app/releases.js", "PIN")
    prefix = f"releases/additions-{revision}/"

    def checked(key, digest, size=None):
        path = prefix + key
        body = read(path, size)
        require(
            len(body) <= INDEX_LIMIT if size is None else len(body) == size,
            f"{path} size",
        )
        require(hashlib.sha256(body).hexdigest() == digest, f"{path} SHA-256")
        return json.loads(gzip.decompress(body) if size is not None else body)

    index = checked("index.json", revision)
    require(
        index["schema"] == 1 and index["parent"] == parent, "Wrong schema or parent"
    )
    require(set(index["inputs"]) == KINDS, "Incomplete additions inputs")
    seen = set()
    count = 0
    for state, counties in sorted(index["states"].items()):
        require(re.fullmatch("[A-Z]{2}", state) and counties, "Invalid state")
        for county, parts in sorted(counties.items()):
            require(re.fullmatch("[0-9]{5}", county) and parts, "Invalid county")
            for kind, (rows, size, digest) in parts.items():
                require(
                    kind in KINDS
                    and re.fullmatch(SHA, digest)
                    and type(rows) is int
                    and rows > 0
                    and type(size) is int
                    and size > 0,
                    f"Invalid index entry {kind}/{state}/{county}",
                )
                if not full and kind in seen:
                    continue
                key = f"{kind}/{state}/{county}.json.gz"
                data = checked(key, digest, size)
                require(
                    (data["state"], data["county"], data["year"])
                    == (state, county, 2027),
                    f"Wrong county or year {key}",
                )
                if kind == "prices":
                    column = data["fields"].index("plans")
                    actual = sum(len(row[column]) for row in data["rows"])
                else:
                    actual = len(data["plans" if kind == "catalog" else "records"])
                require(actual == rows, f"Wrong row count {key}")
                count += 1
                seen.add(kind)
    require(seen == KINDS, "Incomplete county coverage")
    return f"{prefix} verified index and {count} county objects"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--published", action="store_true")
    mode.add_argument("--local", type=Path, metavar="R2_ROOT")
    parser.add_argument(
        "--all", action="store_true", help="Check every public county object"
    )
    args = parser.parse_args()
    if args.published:
        with closing(http.client.HTTPSConnection(HOST, timeout=30)) as client:
            print(
                verify(
                    lambda path, size: public_bytes(client, path, size), full=args.all
                )
            )
    else:
        root = args.local.resolve(strict=True)

        def local(path, size):
            f = root / path
            require(f.resolve(strict=True) == f, f"Unexpected symlink {path}")
            return f.read_bytes()

        print(verify(local, full=True))


if __name__ == "__main__":
    main()
