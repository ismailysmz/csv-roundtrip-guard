#!/usr/bin/env python3
"""Exact, key-based CSV roundtrip auditing. No third-party dependencies."""

import argparse
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

VERSION = "1.0.0"


class AuditError(ValueError):
    """An audit could not be completed."""


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def delimiter(value):
    if value == "tab":
        return "\t"
    if len(value) != 1 or value in '\r\n\x00"':
        raise argparse.ArgumentTypeError("use one delimiter character or 'tab'")
    return value


def load(path, keys, encoding, separator, limit, side):
    records = {}
    try:
        with Path(path).open(encoding=encoding, newline="") as stream:
            reader = csv.reader(stream, delimiter=separator, strict=True)
            header = next(reader, None)
            if not header or any(not name.strip() for name in header):
                raise AuditError(f"{side}: missing or empty column name")
            if len(header) != len(set(header)):
                raise AuditError(f"{side}: duplicate column names")
            if not set(keys).issubset(header):
                raise AuditError(f"{side}: requested key column is absent")
            key_positions = [header.index(key) for key in keys]
            for number, row in enumerate(reader, start=1):
                if number > limit:
                    raise AuditError(f"{side}: row limit exceeded; audit incomplete")
                if len(row) != len(header):
                    raise AuditError(f"{side}: inconsistent field count at data record {number}")
                key = tuple(row[index] for index in key_positions)
                if any(not part.strip() for part in key):
                    raise AuditError(f"{side}: blank key at data record {number}")
                if key in records:
                    raise AuditError(f"{side}: duplicate key at data record {number}")
                records[key] = (number, row)
    except (OSError, UnicodeError, LookupError, csv.Error) as exc:
        # Do not echo a path or cell contents into logs.
        raise AuditError(f"{side}: read failed ({type(exc).__name__}); check path, encoding, dialect and field size") from None
    return header, records


def category(before, after):
    if before and not after:
        return "value_became_empty"
    if not before and after:
        return "empty_became_value"
    if re.fullmatch(r"0[0-9]+", before) and after == (before.lstrip("0") or "0"):
        return "leading_zeros_lost"
    if before.strip() == after.strip():
        return "whitespace_changed"
    if unicodedata.normalize("NFC", before) == unicodedata.normalize("NFC", after):
        return "unicode_normalization_changed"
    if before.casefold() == after.casefold():
        return "case_changed"
    numeric = r"[+-]?(?:[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)(?:[eE][+-]?[0-9]+)?"
    if re.fullmatch(numeric, before) and re.fullmatch(numeric, after):
        return "numeric_text_changed"
    date = r"[0-9]{1,4}[-/.][0-9]{1,2}[-/.][0-9]{1,4}"
    if re.fullmatch(date, before) and re.fullmatch(date, after):
        return "date_text_changed"
    return "text_changed"


def audit(args):
    if len(args.key) != len(set(args.key)):
        raise AuditError("key columns must be distinct")
    bh, before = load(args.before, args.key, args.before_encoding,
                      args.before_delimiter, args.max_rows, "before")
    ah, after = load(args.after, args.key, args.after_encoding,
                     args.after_delimiter, args.max_rows, "after")
    common = [(name, index, ah.index(name)) for index, name in enumerate(bh) if name in ah]
    added_columns = [name for name in ah if name not in bh]
    removed_columns = [name for name in bh if name not in ah]
    added = sum(key not in before for key in after)
    removed = sum(key not in after for key in before)
    counts = {}
    examples = []
    changed_cells = 0
    changed_records = 0
    for key, (before_number, old) in before.items():
        if key not in after:
            continue
        after_number, new = after[key]
        record_changed = False
        for name, bi, ai in common:
            if old[bi] == new[ai]:
                continue
            record_changed = True
            changed_cells += 1
            kind = category(old[bi], new[ai])
            counts[kind] = counts.get(kind, 0) + 1
            if len(examples) < args.max_examples:
                example = {"before_record": before_number, "after_record": after_number,
                           "column": name, "category": kind}
                if args.show_values:
                    example.update(key=list(key), before=old[bi], after=new[ai])
                examples.append(example)
        changed_records += int(record_changed)
    different = bool(added_columns or removed_columns or added or removed or changed_cells)
    return {
        "schema_version": 1, "tool_version": VERSION,
        "status": "different" if different else "equal",
        "comparison": "exact decoded cell strings, matched by unique key",
        "before_rows": len(before), "after_rows": len(after),
        "matched_rows": len(before) - removed,
        "added_rows": added, "removed_rows": removed,
        "added_columns": added_columns, "removed_columns": removed_columns,
        "changed_records": changed_records, "changed_cells": changed_cells,
        "categories": counts, "examples": examples,
        "examples_truncated": changed_cells > len(examples),
        "values_included": args.show_values,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--key", action="append", required=True, help="repeat for a composite key")
    parser.add_argument("--before-delimiter", type=delimiter, default=",")
    parser.add_argument("--after-delimiter", type=delimiter, default=",")
    parser.add_argument("--before-encoding", default="utf-8-sig")
    parser.add_argument("--after-encoding", default="utf-8-sig")
    parser.add_argument("--max-rows", type=positive, default=200_000)
    parser.add_argument("--max-examples", type=positive, default=20)
    parser.add_argument("--show-values", action="store_true", help="include raw key/cell values in examples")
    parser.add_argument("--report", type=Path, help="create a new JSON file; refuse to overwrite")
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args(argv)
    try:
        report = audit(args)
        result = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.report:
            # Exclusive creation also rejects symlinks and input paths.
            with args.report.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(result)
        else:
            sys.stdout.write(result)
        return int(report["status"] == "different")
    except (AuditError, OSError, UnicodeError) as exc:
        message = str(exc) if isinstance(exc, AuditError) else f"report write failed ({type(exc).__name__})"
        sys.stderr.write(json.dumps({"schema_version": 1, "status": "error", "error": message}) + "\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
