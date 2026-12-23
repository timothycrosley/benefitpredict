"""Generate and validate site/wa/king/procedure-vocab.js from procedure_vocab.py."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from benefitpredict.procedure_vocab import (
    VALID_CONTRAST_VALUES,
    VALID_REVIEW_STATUSES,
    VOCABULARY,
)

OUT = ROOT / "site/wa/king/procedure-vocab.js"
DEFAULT_DENY = ROOT / "build/hf-wa/deny.json"
VALID_CODE = re.compile(r"^(?:\d{5}|\d{4}[A-Z]|[A-CE-Z]\d{4}|MS-DRG-\d{3})$")
CDT_CODE = re.compile(r"^D\d{4}$")


def build_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for c in VOCABULARY:
        if c.review_status == "excluded":
            continue
        row: dict[str, object] = {
            "id": c.id,
            "name": c.name,
            "cat": c.category,
            "summary": c.summary,
            "codes": list(c.codes),
            "aliases": list(c.aliases),
            "related": list(c.related_terms),
            "row": c.benefit_row,
            "sys": c.system,
        }
        if c.sources:
            row["sources"] = list(c.sources)
        if c.billing_unit:
            row["unit"] = c.billing_unit
        if c.price_scope:
            row["scope"] = c.price_scope
        if c.caution:
            row["caution"] = c.caution
        if c.contrast:
            row["contrast"] = c.contrast
        if c.priority:
            row["pri"] = c.priority
        rows.append(row)
    return rows


def render_module() -> str:
    payload = json.dumps(build_rows(), ensure_ascii=False, separators=(",", ":"))
    return (
        "// Generated from src/benefitpredict/procedure_vocab.py via scripts/build_procedure_vocab.py.\n"
        "// Independently authored patient-friendly medical service vocabulary.\n"
        "// Never includes AMA (CPT) or ADA (CDT) descriptor text.\n"
        f"export const PROCEDURE_VOCAB = {payload};\n\n"
        "export const VOCAB_BY_CODE = new Map();\n"
        "for (const entry of PROCEDURE_VOCAB) {\n"
        "  for (const code of entry.codes) {\n"
        "    if (!VOCAB_BY_CODE.has(code)) VOCAB_BY_CODE.set(code, entry);\n"
        "  }\n"
        "}\n\n"
        "export function getProcedureInfo(code) {\n"
        "  const clean = String(code || \"\").trim().toUpperCase();\n"
        "  if (!clean) return null;\n"
        "  const key = /^\\d{3}$/.test(clean) ? `MS-DRG-${clean}` : clean;\n"
        "  return VOCAB_BY_CODE.get(key) || null;\n"
        "}\n"
    )


def _load_deny_words(deny_path: Path | None) -> set[str] | None:
    target = deny_path or DEFAULT_DENY
    if target.is_file():
        data = json.loads(target.read_text(encoding="utf-8"))
        return set(data)
    if deny_path is not None:
        return None
    try:
        import duckdb
        from scripts import wa_scan

        return set(wa_scan.terms(duckdb.connect()))
    except Exception:
        return None


def validate_vocab(
    *,
    require_scanner: bool = False,
    deny_path: Path | None = None,
    check_sync: bool = True,
    out_path: Path | None = None,
) -> tuple[list[str], bool]:
    """Validate structure, prohibited code systems, duplicates, JS sync, and wa_scan wording.

    Returns ``(errors, scanner_checked)`` where ``scanner_checked`` is True only when
    the non-empty restricted-wording dictionary was actually scanned.
    """
    errors: list[str] = []
    seen_ids: set[str] = set()
    seen_codes: set[str] = set()

    for c in VOCABULARY:
        if c.review_status not in VALID_REVIEW_STATUSES:
            errors.append(f"invalid review_status {c.review_status!r}: {c.id}")
        if c.review_status in {"verified", "reviewed"} and not c.review_evidence.strip():
            errors.append(f"review_status {c.review_status!r} requires review_evidence: {c.id}")
        if c.contrast not in VALID_CONTRAST_VALUES:
            errors.append(f"invalid contrast qualifier {c.contrast!r}: {c.id}")

    rows = build_rows()
    for row in rows:
        cid = str(row["id"])
        if cid in seen_ids:
            errors.append(f"duplicate concept id: {cid}")
        seen_ids.add(cid)
        for code in row["codes"]:  # type: ignore[union-attr]
            if CDT_CODE.fullmatch(code):
                errors.append(f"prohibited CDT code: {code} ({cid})")
            elif not VALID_CODE.fullmatch(code):
                errors.append(f"invalid billing code format: {code} ({cid})")
            if code in seen_codes:
                errors.append(f"duplicate billing code mapping: {code} ({cid})")
            seen_codes.add(code)

    target_out = out_path or OUT
    if check_sync:
        if not target_out.is_file():
            errors.append(f"generated JS module is missing: {target_out}")
        else:
            expected = render_module()
            if target_out.read_text(encoding="utf-8") != expected:
                errors.append(f"{target_out} is out of sync with procedure_vocab.py")

    words = _load_deny_words(deny_path)
    scanner_checked = False
    if not words:
        if require_scanner:
            reason = "empty" if words is not None else "unavailable"
            errors.append(
                f"required restricted-wording dictionary is {reason} ({deny_path or DEFAULT_DENY})"
            )
    else:
        from scripts import wa_scan

        scanner = wa_scan.Scan(words)
        scanner_checked = True
        for row in rows:
            code = row["codes"][0]  # type: ignore[index]
            for field in ("id", "name", "cat", "summary", "unit", "scope", "caution"):
                val = row.get(field)
                if isinstance(val, str) and val:
                    try:
                        scanner.string(val)
                    except ValueError:
                        errors.append(f"restricted-wording match: {code} [{field}]")
            for field in ("aliases", "related"):
                for val in row.get(field, ()):  # type: ignore[union-attr]
                    try:
                        scanner.string(val)
                    except ValueError:
                        errors.append(f"restricted-wording match: {code} [{field}]")

    return errors, scanner_checked


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate", action="store_true", help="Validate without rewriting JS")
    parser.add_argument(
        "--require-scanner",
        action="store_true",
        help="Fail if the private restricted-wording deny list is unavailable or empty",
    )
    parser.add_argument("--deny", type=Path, default=None, help="Path to deny.json")
    args = parser.parse_args()

    # Always validate in memory BEFORE writing the public JS module.
    errors, scanner_checked = validate_vocab(
        require_scanner=args.require_scanner,
        deny_path=args.deny,
        check_sync=args.validate,
    )
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        raise SystemExit(1)

    if not args.validate:
        content = render_module()
        OUT.write_text(content, encoding="utf-8")
        print(f"Wrote {len(VOCABULARY)} concepts to {OUT.relative_to(ROOT)} ({len(content):,} bytes)")

    mode = "full (with restricted-wording scanner)" if scanner_checked else "structural only (private scanner unavailable)"
    print(f"Validated {len(VOCABULARY)} concepts cleanly [{mode}].")


if __name__ == "__main__":
    main()
