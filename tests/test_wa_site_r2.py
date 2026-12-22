"""Verify WA R2 manifest integrity checks and standalone deployment script execution."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import wa_site_r2 as r2

ROOT = Path(__file__).resolve().parents[1]


def _make_manifest(entries, version="wa-site-test"):
    tree = hashlib.sha256()
    total = 0
    for e in entries:
        total += e["bytes"]
        tree.update(e["path"].encode() + b"\0" + bytes.fromhex(e["sha256"]))
    sha = tree.hexdigest()
    manifest = {
        "version": version,
        "base": f"https://data.benefitpredict.org/releases/{version}/WA/",
        "files": len(entries),
        "bytes": total,
        "sha256": sha,
        "entries": entries,
    }
    ptr = {k: manifest[k] for k in ("version", "base", "files", "bytes", "sha256")}
    return manifest, ptr


def test_verify_manifest_accepts_staged_release():
    ptr = json.loads(r2.MANIFEST_IN_GIT.read_text())
    manifest = json.loads((r2.STAGE_DIR / "manifest.json").read_text())
    entries = r2._verify_manifest(manifest, ptr)
    assert len(entries) == ptr["files"]


def test_verify_manifest_rejects_empty_entries_with_spoofed_sha256():
    h = hashlib.sha256(b"hello").hexdigest()
    manifest, ptr = _make_manifest([{"path": "data/a.json", "bytes": 5, "sha256": h}])
    spoofed = {**manifest, "entries": []}
    with pytest.raises(RuntimeError, match="no entries"):
        r2._verify_manifest(spoofed, ptr)


def test_verify_manifest_rejects_tampered_entry_or_traversal():
    h1 = hashlib.sha256(b"hello").hexdigest()
    h2 = hashlib.sha256(b"world").hexdigest()
    manifest, ptr = _make_manifest([{"path": "data/a.json", "bytes": 5, "sha256": h1}])
    tampered = {**manifest, "entries": [{"path": "data/a.json", "bytes": 5, "sha256": h2}]}
    with pytest.raises(RuntimeError, match="Recomputed"):
        r2._verify_manifest(tampered, ptr)

    traversal, t_ptr = _make_manifest([{"path": "../escape.json", "bytes": 5, "sha256": h1}])
    with pytest.raises(RuntimeError, match="Invalid"):
        r2._verify_manifest(traversal, t_ptr)


def test_source_directory_runs_as_standalone_script():
    res = subprocess.run(
        [sys.executable, str(ROOT / "scripts/source_directory.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr


def test_stamp_settles_dependency_chains_and_reports_cycles(tmp_path, monkeypatch):
    monkeypatch.setattr(r2, "SITE_WA", tmp_path)
    # a0 imports a1 imports a2 ...: files are visited importer first, one level settling per pass.
    names = [f"a{n}.js" for n in range(10)]
    for importer, target in zip(names, names[1:]):
        (tmp_path / importer).write_text(f'import "./{target}?v=old";\n')
    (tmp_path / names[-1]).write_text("export {};\n")
    r2._refresh_version_hashes()
    for importer, target in zip(names, names[1:]):
        assert f'"./{target}?v={r2._sha256(tmp_path / target)[:10]}"' in (tmp_path / importer).read_text()

    (tmp_path / names[-1]).write_text('import "./a0.js?v=old";\n')
    with pytest.raises(RuntimeError, match="cycle"):
        r2._refresh_version_hashes()
