import csv as _csv
from diff import (read_csv, index_by_key, compare_columns, diff_tables,
                  build_changelog, main)


def test_read_csv(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("id,name\n1,Alice\n2,Bob\n")
    header, rows = read_csv(str(p))
    assert header == ["id", "name"]
    assert rows == [["1", "Alice"], ["2", "Bob"]]


def test_read_csv_empty(tmp_path):
    p = tmp_path / "e.csv"
    p.write_text("")
    assert read_csv(str(p)) == ([], [])


def test_index_by_key_single_and_composite():
    header = ["id", "yr", "amt"]
    rows = [["1", "26", "100"], ["2", "26", "200"]]
    idx, dupes = index_by_key(header, rows, ["id"])
    assert set(idx) == {("1",), ("2",)}
    assert idx[("1",)] == {"id": "1", "yr": "26", "amt": "100"}
    assert dupes == []
    idx2, _ = index_by_key(header, rows, ["id", "yr"])
    assert set(idx2) == {("1", "26"), ("2", "26")}


def test_index_by_key_flags_duplicates():
    header = ["id", "amt"]
    rows = [["1", "100"], ["1", "999"]]
    idx, dupes = index_by_key(header, rows, ["id"])
    assert dupes == [("1",)]
    assert idx[("1",)]["amt"] == "999"   # last wins


def test_compare_columns_common_minus_key():
    old = ["id", "name", "amt"]
    new = ["id", "name", "amt"]
    assert compare_columns(old, new, ["id"], set(), set()) == ["name", "amt"]


def test_compare_columns_respects_ignore_and_only():
    old = ["id", "name", "amt", "ts"]
    new = ["id", "name", "amt", "ts"]
    assert compare_columns(old, new, ["id"], {"ts"}, set()) == ["name", "amt"]
    assert compare_columns(old, new, ["id"], set(), {"amt"}) == ["amt"]


def test_compare_columns_only_common_columns():
    old = ["id", "name", "old_only"]
    new = ["id", "name", "new_only"]
    assert compare_columns(old, new, ["id"], set(), set()) == ["name"]


def _fix():
    old_h = ["id", "name", "amt"]
    old_r = [["1", "Alice", "100"], ["2", "Bob", "200"], ["3", "Carol", "300"]]
    new_h = ["id", "name", "amt"]
    new_r = [["1", "Alice", "150"], ["2", "Bob", "200"], ["4", "Dave", "400"]]
    return old_h, old_r, new_h, new_r


def test_diff_added_dropped_changed_unchanged():
    oh, orow, nh, nrow = _fix()
    res = diff_tables(oh, orow, nh, nrow, ["id"])
    assert res["added"] == [("4",)]
    assert res["dropped"] == [("3",)]
    assert res["changed"] == [{"key": ("1",), "column": "amt", "old": "100", "new": "150"}]
    assert res["unchanged"] == 1                     # id 2


def test_diff_reports_column_add_remove():
    res = diff_tables(["id", "a"], [["1", "x"]], ["id", "b"], [["1", "y"]], ["id"])
    assert res["columns_added"] == ["b"]
    assert res["columns_removed"] == ["a"]
    assert res["changed"] == []                      # 'a'/'b' aren't common, so not compared


def test_diff_ignore_excludes_change():
    oh = ["id", "amt", "ts"]
    nh = ["id", "amt", "ts"]
    res = diff_tables(oh, [["1", "100", "jan"]], nh, [["1", "100", "feb"]], ["id"], ignore_cols=["ts"])
    assert res["changed"] == [] and res["unchanged"] == 1


def test_build_changelog_long_format():
    result = {
        "added": [("4",)], "dropped": [("3",)],
        "changed": [{"key": ("1",), "column": "amt", "old": "100", "new": "150"}],
    }
    header, rows = build_changelog(result)
    assert header == ["change_type", "key", "column", "old_value", "new_value"]
    assert ["added", "4", "", "", ""] in rows
    assert ["dropped", "3", "", "", ""] in rows
    assert ["changed", "1", "amt", "100", "150"] in rows
    assert len(rows) == 3


def test_build_changelog_joins_composite_key():
    result = {"added": [], "dropped": [], "changed": [{"key": ("1", "26"), "column": "amt", "old": "1", "new": "2"}]}
    _, rows = build_changelog(result)
    assert rows[0][1] == "1 | 26"


def _write(path, header, rows):
    with open(path, "w", newline="") as f:
        w = _csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def test_cli_writes_changelog(tmp_path, capsys):
    old = tmp_path / "old.csv"
    new = tmp_path / "new.csv"
    _write(old, ["id", "amt"], [["1", "100"], ["2", "200"], ["3", "300"]])
    _write(new, ["id", "amt"], [["1", "150"], ["2", "200"], ["4", "400"]])
    rc = main([str(old), str(new), "--key", "id", "-o", str(tmp_path / "chg.csv")])
    assert rc == 0
    out = (tmp_path / "chg.csv").read_text()
    assert "changed,1,amt,100,150" in out
    assert "added,4,,," in out
    assert "dropped,3,,," in out
    summary = capsys.readouterr().out
    assert "Added:   1" in summary and "Dropped: 1" in summary


def test_cli_errors_on_missing_key_column(tmp_path):
    old = tmp_path / "o.csv"
    new = tmp_path / "n.csv"
    _write(old, ["id"], [["1"]])
    _write(new, ["id"], [["1"]])
    assert main([str(old), str(new), "--key", "nope"]) == 2
