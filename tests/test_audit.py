import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/csv-roundtrip-guard/scripts/audit.py"


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def write(self, name, rows, delimiter=",", encoding="utf-8"):
        path = self.directory / name
        with path.open("w", encoding=encoding, newline="") as stream:
            csv.writer(stream, delimiter=delimiter).writerows(rows)
        return path

    def run_audit(self, before, after, *options):
        result = subprocess.run([sys.executable, str(SCRIPT), str(before), str(after),
                                 "--key", "id", *options], capture_output=True, text=True)
        return result.returncode, json.loads(result.stdout or result.stderr)

    def test_reordering_quoting_bom_and_crlf_do_not_change_cells(self):
        before = self.write("a.csv", [["id", "name"], ["a", "İpek\nÇağrı"], ["b", "x,y"]])
        after = self.write("b.csv", [["name", "id"], ["x,y", "b"], ["İpek\nÇağrı", "a"]], encoding="utf-8-sig")
        status, report = self.run_audit(before, after)
        self.assertEqual(status, 0)
        self.assertEqual(report["matched_rows"], 2)

    def test_full_difference_count_with_bounded_redacted_examples(self):
        before = self.write("a.csv", [["id", "code", "amount"], ["secret-key", "001", "9007199254740993"]])
        after = self.write("b.csv", [["id", "code", "amount"], ["secret-key", "1", "9007199254740992"]])
        status, report = self.run_audit(before, after, "--max-examples", "1")
        self.assertEqual(status, 1)
        self.assertEqual(report["changed_cells"], 2)
        self.assertEqual(report["categories"]["leading_zeros_lost"], 1)
        self.assertEqual(report["categories"]["numeric_text_changed"], 1)
        self.assertTrue(report["examples_truncated"])
        self.assertNotIn("secret-key", json.dumps(report))
        self.assertNotIn("9007199254740993", json.dumps(report))

    def test_explicit_value_disclosure(self):
        a = self.write("a.csv", [["id", "v"], ["sensitive", "001"]])
        b = self.write("b.csv", [["id", "v"], ["sensitive", "1"]])
        _, report = self.run_audit(a, b, "--show-values")
        self.assertEqual(report["examples"][0]["before"], "001")
        self.assertEqual(report["examples"][0]["key"], ["sensitive"])

    def test_added_removed_rows_and_columns(self):
        a = self.write("a.csv", [["id", "old"], ["a", "v"], ["b", "w"]])
        b = self.write("b.csv", [["id", "new"], ["a", "x"], ["c", "y"]])
        status, report = self.run_audit(a, b)
        self.assertEqual(status, 1)
        self.assertEqual((report["added_rows"], report["removed_rows"]), (1, 1))
        self.assertEqual(report["removed_columns"], ["old"])
        self.assertEqual(report["added_columns"], ["new"])

    def test_changed_keys_are_not_guessed(self):
        a = self.write("a.csv", [["id", "v"], ["001", "same"]])
        b = self.write("b.csv", [["id", "v"], ["1", "same"]])
        status, report = self.run_audit(a, b)
        self.assertEqual(status, 1)
        self.assertEqual(report["matched_rows"], 0)
        self.assertEqual(report["changed_cells"], 0)
        self.assertEqual(report["removed_rows"], 1)

    def test_composite_key(self):
        a = self.write("a.csv", [["id", "line", "v"], ["a", "1", "x"], ["a", "2", "y"]])
        status, report = self.run_audit(a, a, "--key", "line")
        self.assertEqual(status, 0)
        self.assertEqual(report["matched_rows"], 2)

    def test_invalid_inputs_never_report_equal(self):
        valid = self.write("valid.csv", [["id", "v"], ["a", "x"]])
        cases = [[], [["id", "id"]], [["id", " "]], [["other", "v"]],
                 [["id", "v"], ["a", "x"], ["a", "y"]],
                 [["id", "v"], [" ", "x"]], [["id", "v"], ["a"]],
                 [["id", "v"], []]]
        for index, rows in enumerate(cases):
            with self.subTest(index=index):
                invalid = self.write(f"invalid{index}.csv", rows)
                status, report = self.run_audit(invalid, valid)
                self.assertEqual(status, 2)
                self.assertEqual(report["status"], "error")

    def test_invalid_encoding_and_malformed_quoting(self):
        valid = self.write("valid.csv", [["id", "v"], ["a", "x"]])
        invalid = self.directory / "invalid.csv"
        for content in (b'id,v\na,\xff\n', b'id,v\na,"unclosed\n'):
            invalid.write_bytes(content)
            status, _ = self.run_audit(invalid, valid)
            self.assertEqual(status, 2)

    def test_locale_and_encoding_are_explicit(self):
        rows = [["id", "name", "amount"], ["a", "İpek Şule Çağrı", "1.234,56"]]
        a = self.write("a.csv", rows, ";", "cp1254")
        b = self.write("b.csv", rows, "\t", "utf-8")
        status, report = self.run_audit(a, b, "--before-delimiter", ";", "--after-delimiter", "tab",
                                      "--before-encoding", "cp1254")
        self.assertEqual(status, 0)
        self.assertEqual(report["changed_cells"], 0)

    def test_unicode_whitespace_case_empty_and_dates_stay_significant(self):
        a = self.write("a.csv", [["id", "v"], ["a", "é"], ["b", " x "], ["c", "Name"],
                                ["d", "03/04/2026"], ["e", ""], ["f", "value"]])
        b = self.write("b.csv", [["id", "v"], ["a", "e\u0301"], ["b", "x"], ["c", "name"],
                                ["d", "04/03/2026"], ["e", "0"], ["f", ""]])
        status, report = self.run_audit(a, b)
        self.assertEqual(status, 1)
        self.assertEqual(report["changed_cells"], 6)
        self.assertEqual(len(report["categories"]), 6)

    def test_row_limit_fails_instead_of_sampling(self):
        a = self.write("a.csv", [["id"], ["a"], ["b"]])
        status, report = self.run_audit(a, a, "--max-rows", "1")
        self.assertEqual(status, 2)
        self.assertIn("incomplete", report["error"])

    def test_report_never_overwrites_input_or_existing_output(self):
        a = self.write("a.csv", [["id", "v"], ["a", "x"]])
        original = a.read_bytes()
        status, _ = self.run_audit(a, a, "--report", str(a))
        self.assertEqual(status, 2)
        self.assertEqual(a.read_bytes(), original)
        output = self.directory / "report.json"
        process = subprocess.run([sys.executable, str(SCRIPT), str(a), str(a), "--key", "id",
                                  "--report", str(output)], capture_output=True)
        self.assertEqual(process.returncode, 0)
        self.assertEqual(json.loads(output.read_text())["status"], "equal")
        status, _ = self.run_audit(a, a, "--report", str(output))
        self.assertEqual(status, 2)

    def test_symlink_report_does_not_overwrite_target(self):
        a = self.write("a.csv", [["id"], ["a"]])
        link = self.directory / "link.json"
        link.symlink_to(a)
        status, _ = self.run_audit(a, a, "--report", str(link))
        self.assertEqual(status, 2)
        self.assertEqual(a.read_text().splitlines(), ["id", "a"])

    def test_formula_cells_are_compared_as_text(self):
        a = self.write("a.csv", [["id", "v"], ["a", '=HYPERLINK("https://example.invalid")']])
        status, _ = self.run_audit(a, a)
        self.assertEqual(status, 0)


if __name__ == "__main__":
    unittest.main()
