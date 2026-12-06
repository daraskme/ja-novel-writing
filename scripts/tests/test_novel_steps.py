# -*- coding: utf-8 -*-
"""novel_steps.py: 既存スクリプトをまとめて呼ぶ手順が、個別に呼んだときと同じ結果・同じ止まり方になるかを CLI で確かめる。"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_project_tools as fixture  # noqa: E402

STEPS = SCRIPTS / "novel_steps.py"
FACTS = (
    '{"id":"ch001-01","ch":1,"fact":"壮吉は 7 に横棒を入れて書く","chars":["C01","C04"],"status":"proposed","quote":"七の腹に"}\n'
    '{"id":"ch001-02","ch":1,"fact":"下の湯の湯銭は町民 200 円","chars":["C03"],"status":"confirmed","quote":"二百円"}\n'
)


def run(script, *args, cwd=None):
    return subprocess.run([sys.executable, str(script), *map(str, args)], cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8")


class NovelStepsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="novel-steps-test-")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.root = self.tmp / "my-novel"
        fixture.make_project(self.root)
        self.chapter = self.root / "manuscript" / "ch001.md"
        self.chapter.write_text(fixture.CHAPTER, encoding="utf-8")

    def steps(self, *args, code=0, cwd=None):
        result = run(STEPS, *args, cwd=cwd)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def test_prep_runs_ledger_then_pack_and_matches_separate_commands(self):
        ledger = run(SCRIPTS / "ledger_lint.py", "--project", self.root, "--chapter", 1)
        self.assertEqual(ledger.returncode, 0, ledger.stdout + ledger.stderr)
        result = self.steps("prep", "--project", self.root, "--chapter", 1)
        self.assertIn(ledger.stdout.strip(), result.stdout)
        pack = self.root / "work" / "ch001.pack.md"
        combined = pack.read_text(encoding="utf-8")
        pack.unlink()
        separate = run(SCRIPTS / "build_context.py", "--project", self.root, "--chapter", 1)
        self.assertEqual(separate.returncode, 0)
        self.assertEqual(combined, pack.read_text(encoding="utf-8"))

    def test_prep_stops_without_pack_when_ledger_fails(self):
        beat = self.root / "plot" / "beats" / "ch001.toml"
        beat.write_text(beat.read_text(encoding="utf-8").replace('characters = ["C01", "C02"]', 'characters = ["C01", "C09"]', 1),
                        encoding="utf-8")
        ledger = run(SCRIPTS / "ledger_lint.py", "--project", self.root, "--chapter", 1)
        self.assertEqual(ledger.returncode, 1)
        result = self.steps("prep", "--project", self.root, "--chapter", 1, code=1)
        self.assertIn("パックは作っていない", result.stdout)
        self.assertFalse((self.root / "work" / "ch001.pack.md").exists())

    def test_prep_passes_build_context_options_and_exit_code(self):
        result = self.steps("prep", "--project", self.root, "--chapter", 1, "--budget", 10, code=2)
        self.assertIn("予算", result.stderr)

    def test_saved_prints_both_outputs_and_keeps_lint_exit_code(self):
        lint = run(SCRIPTS / "novel_lint.py", self.chapter, "--project", self.root)
        count = run(SCRIPTS / "count_chars.py", self.chapter)
        result = self.steps("saved", self.chapter, "--project", self.root, code=lint.returncode)
        self.assertIn(lint.stdout.strip(), result.stdout)
        self.assertIn(count.stdout.strip(), result.stdout)

    def test_saved_reports_lint_fail_as_one_and_missing_file_as_two(self):
        bad = self.tmp / "bad.md"
        bad.write_text("　彼女は「ありがとう」の四文字を、紙の端に書いた……。それだけだった…\n", encoding="utf-8")
        lint = run(SCRIPTS / "novel_lint.py", bad, "--length", "flash", "--only", "NCM")
        self.assertEqual(lint.returncode, 1)
        self.steps("saved", bad, "--length", "flash", "--only", "NCM", code=1)
        self.steps("saved", self.tmp / "none.md", code=2)

    def test_revised_prints_lint_and_diff(self):
        before = self.tmp / "r0.md"
        before.write_text("　返事はまだ来ていなかった。\n", encoding="utf-8")
        after = self.tmp / "r1.md"
        after.write_text("　返事は来なかった。\n", encoding="utf-8")
        lint = run(SCRIPTS / "novel_lint.py", after, "--length", "flash")
        diff = run(SCRIPTS / "novel_diff.py", before, after)
        result = self.steps("revised", before, after, "--length", "flash", code=lint.returncode)
        self.assertIn(lint.stdout.strip(), result.stdout)
        self.assertIn(diff.stdout.strip(), result.stdout)
        self.assertEqual(before.read_text(encoding="utf-8"), "　返事はまだ来ていなかった。\n")
        self.steps("revised", self.tmp / "none.md", after, code=2)

    def test_review_inputs_writes_lint_groups_and_cast_facts(self):
        (self.root / "canon" / "facts.jsonl").write_text(FACTS, encoding="utf-8")
        lint = run(SCRIPTS / "novel_lint.py", self.chapter, "--project", self.root, "--only", "NCGM")
        self.steps("review-inputs", "--project", self.root, "--chapter", 1)
        self.assertEqual((self.root / "work" / "ch001.lint.txt").read_text(encoding="utf-8"), lint.stdout)
        facts = (self.root / "work" / "ch001.facts.md").read_text(encoding="utf-8")
        self.assertIn(FACTS.splitlines()[0], facts)       # C01 が登場する。proposed も含める
        self.assertNotIn("ch001-02", facts)               # C03 はこの章に出ない
        self.assertEqual(self.chapter.read_text(encoding="utf-8"), fixture.CHAPTER)

    def test_review_inputs_needs_manuscript_and_beat(self):
        self.chapter.unlink()
        self.steps("review-inputs", "--project", self.root, "--chapter", 1, code=2)
        self.steps("review-inputs", "--project", self.root, "--chapter", 7, code=2)

    def test_ab_copies_both_versions_and_reports_mapping(self):
        old = self.tmp / "r1.md"
        old.write_text("旧\n", encoding="utf-8")
        out = self.tmp / "ab"
        seen = set()
        for _ in range(40):
            result = self.steps("ab", old, self.chapter, "--out-dir", out, "--name", "ch001")
            x = (out / "ch001.X.md").read_text(encoding="utf-8")
            y = (out / "ch001.Y.md").read_text(encoding="utf-8")
            self.assertEqual({x, y}, {"旧\n", fixture.CHAPTER})
            self.assertIn("X = 新版" if x == fixture.CHAPTER else "X = 前の版", result.stdout)
            seen.add(x == fixture.CHAPTER)
        self.assertEqual(seen, {True, False})               # どちらを X にするかは毎回決め直す
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["ch001.X.md", "ch001.Y.md"])   # 対応はファイルに残さない
        self.steps("ab", self.tmp / "none.md", self.chapter, "--out-dir", out, code=2)

    def test_ext_makes_folder_without_sending_and_refuses_nonempty(self):
        recap = self.tmp / "recap.md"
        recap.write_text("あらすじ\n", encoding="utf-8")
        out = self.tmp / "ext" / "ch001"
        self.steps("ext", self.chapter, "--out-dir", out, "--recap", recap, "--genre", "日常の謎")
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["manuscript.md", "recap.md", "request.md"])
        request = (out / "request.md").read_text(encoding="utf-8")
        self.assertTrue(request.startswith("# 原稿を読んでください\n"))
        self.assertIn("先に recap.md（ここまでのあらすじ）を読んでください。\nジャンル: 日常の謎\n", request)
        self.assertNotIn("<!--", request)
        self.assertEqual((out / "manuscript.md").read_text(encoding="utf-8"), fixture.CHAPTER)
        self.steps("ext", self.chapter, "--out-dir", out, code=2)       # 既にある持ち出しフォルダには足さない
        plain = self.tmp / "ext" / "plain"
        self.steps("ext", self.chapter, "--out-dir", plain)
        request = (plain / "request.md").read_text(encoding="utf-8")
        self.assertNotIn("{", request)
        self.assertNotIn("recap.md", request)
        self.assertEqual(sorted(p.name for p in plain.iterdir()), ["manuscript.md", "request.md"])

    def test_calc(self):
        cases = [
            (("chars", "ごめんね"), "4 字"), (("chars", "「ありがとう」"), "5 字"),
            (("morae", "だいじょうぶ"), "5 拍"), (("morae", "しゅっぱつ"), "4 拍"),
            (("nth", "あさがお", 3), "\tが"), (("palindrome", "しんぶんし"), "\t回文"),
            (("date", "2019-10-05"), "Saturday（土曜日）"), (("date", "2018-04-19"), "Thursday（木曜日）"),
            (("days", "2018-04-05", "2018-04-19"), "14 日"), (("days", "2019-10-05", "2019-12-24"), "80 日"),
            (("age", "1998-10-03", "2018-10-02"), "満 19 歳"), (("age", "1998-10-03", "2018-10-03"), "満 20 歳"),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                self.assertIn(expected, self.steps("calc", *args).stdout)
        self.steps("calc", "date", "2023-02-30", code=2)                 # 存在しない日付
        self.steps("calc", "nth", "あさ", 5, code=2)
        self.steps("calc", "days", "2018-04-05", code=2)

    def test_overlap_lists_shared_ten_char_runs(self):
        sample = self.tmp / "見本.txt"
        sample.write_text("山の端に日が落ちると、谷の底から順に冷えてくる。\n別の文。\n", encoding="utf-8")
        mine = self.tmp / "原稿.md"
        mine.write_text("　その夜も、谷の底から順に冷えて\nくるのが分かった。\n", encoding="utf-8")
        out = self.steps("overlap", sample, mine).stdout
        self.assertIn("谷の底から順に冷えて", out)          # 改行をまたいでも拾う（空白と改行は除いて比べる）
        self.assertIn("底から順に冷えてくる", out)
        self.assertIn("共通する 10 字の連なり: 4 件", out)
        other = self.tmp / "別.md"
        other.write_text("　まったく違う文章である。\n", encoding="utf-8")
        self.assertIn("0 件", self.steps("overlap", sample, other).stdout)
        self.steps("overlap", sample, self.tmp / "none.md", code=2)


if __name__ == "__main__":
    unittest.main()
