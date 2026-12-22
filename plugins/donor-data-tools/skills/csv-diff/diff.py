"""Monthly CSV diff — compare two CSV exports of the same report.

Usage: python3 diff.py OLD.csv NEW.csv --key COL[,COL...]
                       [-o CHANGELOG.csv] [--ignore C[,C...]] [--only C[,C...]]
"""
import argparse
import csv
import os
import sys


def read_csv(path):
    with open(path, newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        return [], []
    return rows[0], rows[1:]


def index_by_key(header, rows, key_cols):
    """Return ({key_tuple: {col: value}}, [duplicate_key_tuples]). Last row wins on dup."""
    key_idx = [header.index(k) for k in key_cols]
    result, dupes = {}, []
    for r in rows:
        key = tuple(r[i] if i < len(r) else "" for i in key_idx)
        rowdict = {col: (r[j] if j < len(r) else "") for j, col in enumerate(header)}
        if key in result:
            dupes.append(key)
        result[key] = rowdict
    return result, dupes


def compare_columns(old_header, new_header, key_cols, ignore_cols, only_cols):
    """Columns to compare: present in BOTH files, minus key cols, minus ignore;
    if only_cols given, restrict to those. Ordered by the NEW header."""
    key_cols = set(key_cols)
    cols = [c for c in new_header if c in old_header and c not in key_cols]
    if only_cols:
        cols = [c for c in cols if c in only_cols]
    if ignore_cols:
        cols = [c for c in cols if c not in ignore_cols]
    return cols


def diff_tables(old_header, old_rows, new_header, new_rows, key_cols, ignore_cols=None, only_cols=None):
    ignore_cols = set(ignore_cols or [])
    only_cols = set(only_cols or [])
    old_idx, old_dupes = index_by_key(old_header, old_rows, key_cols)
    new_idx, new_dupes = index_by_key(new_header, new_rows, key_cols)
    cols = compare_columns(old_header, new_header, key_cols, ignore_cols, only_cols)
    old_keys, new_keys = set(old_idx), set(new_idx)
    added = sorted(new_keys - old_keys)
    dropped = sorted(old_keys - new_keys)
    changed = []
    for key in sorted(old_keys & new_keys):
        o, n = old_idx[key], new_idx[key]
        for c in cols:
            if o.get(c, "") != n.get(c, ""):
                changed.append({"key": key, "column": c, "old": o.get(c, ""), "new": n.get(c, "")})
    changed_keys = {ch["key"] for ch in changed}
    return {
        "added": added,
        "dropped": dropped,
        "changed": changed,
        "unchanged": len(old_keys & new_keys) - len(changed_keys),
        "compared_columns": cols,
        "columns_added": [c for c in new_header if c not in old_header],
        "columns_removed": [c for c in old_header if c not in new_header],
        "duplicate_keys": sorted(set(old_dupes) | set(new_dupes)),
    }


def build_changelog(result):
    """Long format: one row per added/dropped key and per changed field."""
    header = ["change_type", "key", "column", "old_value", "new_value"]
    join = lambda k: " | ".join(k)
    rows = []
    for key in result["added"]:
        rows.append(["added", join(key), "", "", ""])
    for key in result["dropped"]:
        rows.append(["dropped", join(key), "", "", ""])
    for ch in result["changed"]:
        rows.append(["changed", join(ch["key"]), ch["column"], ch["old"], ch["new"]])
    return header, rows


def _split(spec):
    return [c.strip() for c in spec.split(",") if c.strip()] if spec else []


def main(argv=None):
    p = argparse.ArgumentParser(description="Diff two CSV exports of the same report.")
    p.add_argument("old")
    p.add_argument("new")
    p.add_argument("--key", required=True, help="comma-separated key column(s)")
    p.add_argument("-o", "--output", help="changelog CSV path (default <new>_changes.csv)")
    p.add_argument("--ignore", help="comma-separated columns to ignore in comparison")
    p.add_argument("--only", help="comma-separated columns to compare (others ignored)")
    a = p.parse_args(argv)

    key_cols = _split(a.key)
    oh, orows = read_csv(a.old)
    nh, nrows = read_csv(a.new)
    missing = sorted({k for k in key_cols if k not in oh or k not in nh})
    if missing:
        print(f"ERROR: key column(s) not present in both files: {missing}", file=sys.stderr)
        return 2

    result = diff_tables(oh, orows, nh, nrows, key_cols, _split(a.ignore), _split(a.only))
    n_changed_rows = len({ch["key"] for ch in result["changed"]})
    print(f"Added:   {len(result['added'])}")
    print(f"Dropped: {len(result['dropped'])}")
    print(f"Changed: {n_changed_rows} rows ({len(result['changed'])} field changes)")
    print(f"Unchanged: {result['unchanged']}")
    if result["columns_added"]:
        print(f"Columns added:   {result['columns_added']}")
    if result["columns_removed"]:
        print(f"Columns removed: {result['columns_removed']}")
    if result["duplicate_keys"]:
        print(f"WARNING: duplicate keys (last row used): {result['duplicate_keys']}", file=sys.stderr)

    out_path = a.output or (os.path.splitext(a.new)[0] + "_changes.csv")
    header, rows = build_changelog(result)
    with open(out_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"Wrote changelog ({len(rows)} rows) to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
