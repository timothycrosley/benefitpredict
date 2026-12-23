import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.national_release import CANDIDATES, hashfile
from scripts.national_verify import verify
from scripts.wa_storage import data_directory, reservation

REENCODE = r"""
from pathlib import Path
import sys
import pyarrow.parquet as pq
folder=Path(sys.argv[1])
tmp=Path(sys.argv[2])
for file in folder.glob("*.parquet"):
 meta=pq.read_metadata(file)
 if any('DICTIONARY' in e for i in range(meta.num_columns) for e in meta.row_group(0).column(i).encodings): continue
 assert 0<meta.num_rows<5000
 table=pq.read_table(file)
 target=tmp/file.name
 pq.write_table(table,target,compression='zstd',use_dictionary=True)
 assert table.equals(pq.read_table(target))
 assert any('DICTIONARY' in e for i in range(meta.num_columns) for e in pq.read_metadata(target).row_group(0).column(i).encodings)
 print(file.name,meta.num_rows)
"""


def main():
    if not __debug__ or "--repair" not in sys.argv:
        raise SystemExit("Requires an unpublished candidate and --repair")
    version, state = sys.argv[1].split("/")
    assert (
        re.fullmatch("[a-f0-9]{16}", version)
        and re.fullmatch("[A-Z]{2}", state)
        and state != "WA"
    )
    folder = CANDIDATES / version / state
    log = Path("build") / f"ship-{version}-{state}.log"
    assert (
        "ValueError: " in log.read_text()
        and " encoding" in log.read_text()
        and "Verified" not in log.read_text()
    )
    assert hashfile(folder / "web/index.json")[:16] == version
    with reservation(2_000_000_000, packaging=True):
        data_directory(folder)
        with TemporaryDirectory(dir=folder.parent) as tmp:
            subprocess.run(
                [
                    "uv",
                    "run",
                    "--offline",
                    "--no-project",
                    "--python",
                    "3.12",
                    "--with",
                    "pyarrow",
                    "python",
                    "-B",
                    "-c",
                    REENCODE,
                    str(folder),
                    tmp,
                ],
                check=True,
            )
            for f in Path(tmp).glob("*.parquet"):
                f.replace(folder / f.name)
        print(verify(folder))


if __name__ == "__main__":
    main()
