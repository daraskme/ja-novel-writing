# -*- coding: utf-8 -*-
"""記録の対象と提出稿の取り違え、古い検査結果の再利用を CLI で検証する。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "novel_check.py"


class NovelCheckTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="novel-check-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.before = self.root / "原文.md"
        self.after = self.root / "提出 稿.md"
        self.record = self.root / "検査.json"
        self.before.write_text("　返事はまだ来ていなかった。\n", encoding="utf-8")
        self.after.write_text("　返事は来なかった。\n", encoding="utf-8")

    def cli(self, *args, code=0, script=SCRIPT):
        result = subprocess.run([sys.executable, str(script), *map(str, args)],
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def record_run(self, *extra, script=SCRIPT):
        result = self.cli("run", self.before, self.after, "--record", self.record,
                          "--length", "flash", "--json", *extra, script=script)
        return json.loads(result.stdout)

    def verify(self, code=0, script=SCRIPT):
        return json.loads(self.cli("verify", self.after, "--record", self.record,
                                   "--json", code=code, script=script).stdout)

    def test_run_records_both_checks_and_keeps_inputs(self):
        original = [p.read_bytes() for p in (self.before, self.after)]
        record = self.record_run()
        self.assertEqual(record, json.loads(self.record.read_text(encoding="utf-8")))
        self.assertEqual(record["status"], "recorded")
        self.assertIn("hits", record["lint"])
        self.assertTrue(record["diff"]["changed"])
        self.assertIn("state", {c["kind"] for b in record["diff"]["blocks"] for c in b["checks"]})
        self.assertEqual([p.read_bytes() for p in (self.before, self.after)], original)
        self.assertEqual(self.verify()["status"], "matched")

    def test_edited_final_is_stale_even_if_only_bom_or_newline_changes(self):
        self.record_run()
        original = self.after.read_bytes()
        for raw in (original + "　朝になった。".encode(), b"\xef\xbb\xbf" + original,
                    original.replace(b"\n", b"\r\n")):
            with self.subTest(raw=raw):
                self.after.write_bytes(raw)
                self.assertIn("after_changed", self.verify(code=1)["mismatches"])

    def test_changed_or_missing_source_is_stale(self):
        self.record_run()
        self.before.write_text("別の原稿。", encoding="utf-8")
        self.assertIn("before_changed", self.verify(code=1)["mismatches"])
        self.before.unlink()
        self.assertIn("before_missing", self.verify(code=1)["mismatches"])

    def test_same_bytes_from_different_final_path_are_not_silently_accepted(self):
        self.record_run()
        other = self.root / "他の稿.md"
        other.write_bytes(self.after.read_bytes())
        result = self.cli("verify", other, "--record", self.record, "--json", code=1)
        self.assertIn("after_path_changed", json.loads(result.stdout)["mismatches"])

    def test_missing_final_is_stale(self):
        self.record_run()
        self.after.unlink()
        self.assertIn("after_missing", self.verify(code=1)["mismatches"])

    def test_project_settings_and_new_override_invalidate_record(self):
        project = self.root / "project"
        (project / "style").mkdir(parents=True)
        (project / "novel.toml").write_text('[work]\nprofile = "web"\nlength = "short"\n', encoding="utf-8")
        record = self.record_run("--project", project)
        self.assertEqual(record["config"]["profile"], "web")
        self.assertEqual(record["config"]["length"], "flash")
        self.assertEqual(self.verify()["status"], "matched")
        (project / "style/lint.json").write_text('{"overrides": {}}', encoding="utf-8")
        self.assertIn("dependencies_changed", self.verify(code=1)["mismatches"])

    def test_tool_and_dictionary_changes_invalidate_record(self):
        local = self.root / "scripts"
        local.mkdir()
        for name in ("novel_check.py", "novel_diff.py", "novel_lint.py"):
            shutil.copy2(SCRIPT.parent / name, local / name)
        shutil.copytree(SCRIPT.parent / "data", local / "data")
        script = local / "novel_check.py"
        self.record_run(script=script)
        self.assertEqual(self.verify(script=script)["status"], "matched")
        for path in (local / "novel_diff.py", local / "data/lexicon.json"):
            with self.subTest(path=path):
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                self.assertIn("dependencies_changed", self.verify(code=1, script=script)["mismatches"])
                path.write_bytes(original)

    def test_existing_record_and_input_paths_are_never_overwritten(self):
        self.record_run()
        for target in (self.record, self.before, self.after):
            with self.subTest(target=target):
                original = target.read_bytes()
                self.cli("run", self.before, self.after, "--record", target, code=2)
                self.assertEqual(target.read_bytes(), original)
        link = self.root / "link.json"
        link.symlink_to(self.after)
        original = self.after.read_bytes()
        self.cli("run", self.before, self.after, "--record", link, code=2)
        self.assertEqual(self.after.read_bytes(), original)

    def test_bad_record_is_an_error(self):
        valid = self.record_run()
        edited = dict(valid)
        edited["lint"] = {"hits": []}
        for value in ("{", "null", "[]", json.dumps(edited), '{"status":"matched"}'):
            with self.subTest(value=value[:25]):
                self.record.write_text(value, encoding="utf-8")
                self.cli("verify", self.after, "--record", self.record, code=2)

    def test_bad_inputs_do_not_leave_a_record(self):
        self.after.write_bytes(b"\xff")
        self.cli("run", self.before, self.after, "--record", self.record, code=2)
        self.assertFalse(self.record.exists())
        self.after.write_text("原稿。", encoding="utf-8")
        self.cli("run", self.before, self.after, "--record", self.record,
                 "--project", self.root / "missing", code=2)
        self.assertFalse(self.record.exists())

    def test_fail_findings_are_recorded_without_claiming_quality(self):
        self.after.write_text("", encoding="utf-8")
        record = self.record_run()
        self.assertTrue(any(h["rule"] == "M01" and h["severity"] == "FAIL" for h in record["lint"]["hits"]))
        self.assertEqual(self.verify()["status"], "matched")
        self.assertIn("品質", record["notice"])

    def test_malformed_project_configuration_does_not_claim_execution(self):
        project = self.root / "project"
        (project / "style").mkdir(parents=True)
        (project / "style/glossary.toml").write_text('terms = [1]\n', encoding="utf-8")
        self.cli("run", self.before, self.after, "--record", self.record,
                 "--project", project, code=2)
        self.assertFalse(self.record.exists())

    def test_unchanged_text_and_plain_output(self):
        self.after.write_bytes(self.before.read_bytes())
        result = self.cli("run", self.before, self.after, "--record", self.record, "--length", "flash")
        self.assertIn("変更なし", result.stdout)
        self.assertIn("検査記録:", result.stdout)
        self.assertEqual(self.verify()["status"], "matched")


if __name__ == "__main__":
    unittest.main()
