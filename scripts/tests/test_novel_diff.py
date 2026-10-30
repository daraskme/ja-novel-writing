# -*- coding: utf-8 -*-
"""推敲差分の CLI を通じて、原文保存・局所性・確認候補の見落としを点検する。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "novel_diff.py"


class NovelDiffTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="novel-diff-test-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.before = self.root / "推敲 前.md"
        self.after = self.root / "推敲 後.md"

    def run_diff(self, before, after, as_json=True):
        old = before.encode("utf-8") if isinstance(before, str) else before
        new = after.encode("utf-8") if isinstance(after, str) else after
        self.before.write_bytes(old)
        self.after.write_bytes(new)
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.before), str(self.after), *(["--json"] if as_json else [])],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(self.before.read_bytes(), old)
        self.assertEqual(self.after.read_bytes(), new)
        return json.loads(result.stdout) if as_json else result.stdout

    def kinds(self, result):
        return {c["kind"] for b in result["blocks"] for c in b["checks"]}

    def test_equal_and_bom_newline_variants_are_quiet(self):
        for old, new in [("", ""), ("彼は行かない。\n", "彼は行かない。\n"),
                         ("\ufeff　彼は行かない。\r\n\r\n「十時？」\r\n", "　彼は行かない。\n\n「十時？」")]:
            with self.subTest(old=old):
                result = self.run_diff(old, new)
                self.assertFalse(result["changed"])
                self.assertEqual(result["blocks"], [])
                self.assertIn("意味の保持", "\n".join(result["notice"]))

    def test_changed_markers_report_original_evidence(self):
        old = "　彼は行かない。来るかもしれない。雨なら、三人で待つ。"
        new = "　彼は行く。来る。雨なので、二人で待つ。"
        result = self.run_diff(old, new)
        self.assertEqual(self.kinds(result), {"speculation", "negation", "condition", "number", "causal"})
        checks = {c["kind"]: c for c in result["blocks"][0]["checks"]}
        self.assertIn("かもしれない", checks["speculation"]["removed"])
        self.assertIn("なら", checks["condition"]["removed"])
        self.assertEqual(checks["number"]["removed"], ["三人"])
        self.assertEqual(checks["number"]["added"], ["二人"])
        self.assertEqual(checks["negation"]["removed"], ["ない"])
        self.assertEqual(checks["negation"]["before"][0]["text"], old)
        self.assertEqual(result["blocks"][0]["before"]["range"], [1, 1])

    def test_uncertainty_suffix_is_not_double_counted_as_negation(self):
        for suffix in ("かもしれない", "かもしれませんでした"):
            with self.subTest(suffix=suffix):
                result = self.run_diff("彼は来る" + suffix + "。", "彼は来る。")
                self.assertEqual(self.kinds(result), {"speculation"})

    def test_equal_counts_do_not_hide_changed_subjects(self):
        old = "太郎は行かない。花子は行く。兄は三人、妹は二人を待つ。"
        new = "太郎は行く。花子は行かない。兄は二人、妹は三人を待つ。"
        result = self.run_diff(old, new)
        checks = {c["kind"]: c for c in result["blocks"][0]["checks"]}
        for kind in ("negation", "number"):
            self.assertIn(kind, checks)
            self.assertEqual(checks[kind]["removed"], [])
            self.assertEqual(checks[kind]["added"], [])
            self.assertEqual(checks[kind]["before"][0]["text"], old)
            self.assertEqual(checks[kind]["after"][0]["text"], new)

    def test_markers_in_unchanged_lines_are_only_context(self):
        old = "彼は三人を待たない。\n窓を開けた。\n雨なら出る。\n"
        new = "彼は三人を待たない。\n窓を閉めた。\n雨なら出る。\n"
        result = self.run_diff(old, new)
        block = result["blocks"][0]
        self.assertEqual(block["checks"], [])
        self.assertEqual(block["before"]["range"], [2, 2])
        self.assertEqual(block["before"]["context_before"], [{"line": 1, "text": "彼は三人を待たない。"}])
        self.assertEqual(block["after"]["context_after"], [{"line": 3, "text": "雨なら出る。"}])

    def test_insertion_uses_real_line_numbers_and_no_old_line(self):
        result = self.run_diff("三人は待たない。\n", "戸が開いた。\n三人は待たない。\n")
        block = result["blocks"][0]
        self.assertEqual(block["kind"], "insert")
        self.assertIsNone(block["before"]["range"])
        self.assertEqual(block["before"]["lines"], [])
        self.assertEqual(block["before"]["context_after"][0]["line"], 1)
        self.assertEqual(block["after"]["range"], [1, 1])
        self.assertEqual(block["after"]["context_after"][0]["line"], 2)
        self.assertEqual(block["checks"], [])

    def test_deletion_from_end_has_no_invented_new_line(self):
        result = self.run_diff("朝が来た。\n戻らない。", "朝が来た。")
        block = result["blocks"][0]
        self.assertEqual(block["kind"], "delete")
        self.assertEqual(block["before"]["range"], [2, 2])
        self.assertIsNone(block["after"]["range"])
        self.assertEqual(block["after"]["context_before"], [{"line": 1, "text": "朝が来た。"}])
        self.assertEqual(block["after"]["context_after"], [])
        self.assertIn("negation", self.kinds(result))

    def test_empty_sides_and_blank_lines_remain_readable(self):
        result = self.run_diff("", "\n")
        self.assertEqual(result["blocks"][0]["after"]["lines"], [{"line": 1, "text": ""}])
        text = self.run_diff("待った。", "", as_json=False)
        self.assertIn("削除: 旧 1 行 → 新 該当行なし", text)
        self.assertIn("- 1 | 待った。", text)

    def test_quotations_keep_nested_and_multiline_context(self):
        old = "「本は『春』。\n明日返す\nと言ったよ」\n"
        new = "「本は『春』。\n今日返す\nと言ったよ」\n"
        result = self.run_diff(old, new)
        self.assertIn("quote", self.kinds(result))
        quote = next(c for c in result["blocks"][0]["checks"] if c["kind"] == "quote")
        self.assertEqual(quote["before"][0], {"line": 2, "text": "明日返す", "matches": ["明日返す"]})
        removed = self.run_diff("彼は『春』を買った。", "彼は春を買った。")
        self.assertIn("quote", self.kinds(removed))
        self.assertIn("台詞や書名とは確定しません", "\n".join(removed["notice"]))

    def test_explicit_documents_include_marker_only_lines_and_respect_escapes(self):
        for old, new in [("＞待って。", "待って。"), ("＞", ""), ("＞今夜", "＞明日")]:
            with self.subTest(old=old):
                self.assertIn("document", self.kinds(self.run_diff(old, new)))
        for prefix in ("\\＞", "＼＞", ">", "　＞"):
            with self.subTest(prefix=prefix):
                self.assertNotIn("document", self.kinds(self.run_diff(prefix + "今夜", prefix + "明日")))

    def test_prose_notation_and_whitespace_are_not_discarded(self):
        old = "　｜春《はる》は《《遠い》》。  \n＊\n"
        new = "｜春《しゅん》は《《遠い》》。\n＊＊\n"
        result = self.run_diff(old, new)
        before_lines = [r["text"] for b in result["blocks"] for r in b["before"]["lines"]]
        after_lines = [r["text"] for b in result["blocks"] for r in b["after"]["lines"]]
        self.assertEqual(before_lines, old.splitlines())
        self.assertEqual(after_lines, new.splitlines())

    def test_plain_semantic_change_is_shown_without_a_marker(self):
        text = self.run_diff("母が父を呼んだ。", "父が母を呼んだ。", as_json=False)
        self.assertIn("- 1 | 母が父を呼んだ。", text)
        self.assertIn("+ 1 | 父が母を呼んだ。", text)
        self.assertIn("[要確認] 全文の照合", text)
        self.assertIn("候補がなくても", text)

    def test_reflow_and_relocation_are_not_called_semantic_errors(self):
        for old, new in [("三人は待たない。彼は来るだろう。", "三人は待たない。\n彼は来るだろう。"),
                         ("三人は待たない。\n雨は止んだ。", "雨は止んだ。\n三人は待たない。")]:
            with self.subTest(old=old):
                text = self.run_diff(old, new, as_json=False)
                self.assertIn("語の移動や段落の分割・結合だけでも候補", text)
                self.assertNotIn("FAIL", text)
                self.assertIn("[要確認]", text)

    def test_repeated_prose_does_not_swallow_unchanged_suffix(self):
        old = ["雨が降っていた。"] * 240
        new = list(old)
        new[120] = "雨が止んだ。"
        result = self.run_diff("\n".join(old), "\n".join(new))
        changed_new = [r for b in result["blocks"] for r in b["after"]["lines"]]
        self.assertEqual(changed_new, [{"line": 121, "text": "雨が止んだ。"}])

    def test_numeric_forms_and_units_preserve_exact_spelling(self):
        result = self.run_diff("３人が12:30に1,000円を払う。", "3人が12:40に1,500円を払う。")
        number = next(c for c in result["blocks"][0]["checks"] if c["kind"] == "number")
        self.assertEqual(number["removed"], ["３人", "12:30", "1,000円"])
        self.assertEqual(number["added"], ["3人", "12:40", "1,500円"])

    def test_kanji_counts_in_prose_keep_their_units(self):
        result = self.run_diff("姉宛ての二通の封筒と三冊の本。", "姉宛ての一通の封筒と四冊の本。")
        number = next(c for c in result["blocks"][0]["checks"] if c["kind"] == "number")
        self.assertEqual(number["removed"], ["二通", "三冊"])
        self.assertEqual(number["added"], ["一通", "四冊"])

    def test_file_errors_are_clean_nonzero_and_do_not_touch_input(self):
        self.before.write_text("元の原稿。", encoding="utf-8")
        for bad in ("missing", "directory", "encoding"):
            with self.subTest(bad=bad):
                path = self.root / bad
                if bad == "directory":
                    path.mkdir()
                elif bad == "encoding":
                    path.write_bytes(b"\xff\xfe")
                result = subprocess.run([sys.executable, str(SCRIPT), str(self.before), str(path), "--json"],
                                        capture_output=True, text=True, encoding="utf-8", check=False)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("エラー:", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.before.read_text(encoding="utf-8"), "元の原稿。")

    def test_sentence_function_causality_and_state_are_review_candidates(self):
        for old, new, kind in [
            ("戻るつもりだった。", "戻った。", "speech_act"),
            ("「一緒に帰る？」", "「一緒に帰ろう」", "speech_act"),
            ("鐘が鳴ったあと、扉が開いた。", "鐘を合図に扉が開いた。", "causal"),
            ("手紙はまだ未開封だった。", "手紙は開封されていた。", "state"),
            ("雨はもう止んだ。", "雨はまだ止まない。", "state"),
        ]:
            with self.subTest(old=old):
                result = self.run_diff(old, new)
                self.assertIn(kind, self.kinds(result))
                check = next(c for c in result["blocks"][0]["checks"] if c["kind"] == kind)
                self.assertEqual(check["before"][0]["text"] if check["before"] else
                                 check["after"][0]["text"], old if check["before"] else new)

    def test_changed_without_candidates_is_distinct_from_unchanged(self):
        cases = [("雨。", "雨。", "unchanged"),
                 ("母が父を呼んだ。", "父が母を呼んだ。", "changed_without_signals"),
                 ("待つつもりだ。", "待った。", "changed_with_signals")]
        for old, new, status in cases:
            with self.subTest(status=status):
                result = self.run_diff(old, new)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["candidate_count"],
                                 sum(len(b["checks"]) for b in result["blocks"]))

    def test_added_narration_commas_are_listed_with_the_original_sentence(self):
        old = "　手紙を破った。窓を開けた。\n「待って、まだ、行かないで」\n　皿を棚に戻した。\n"
        new = "　手紙を、彼は、静かに、破った。窓を開けた。\n「待って、まだ、行かないで」\n　皿を、棚に戻した。\n"
        result = self.run_diff(old, new)
        commas = result["comma_increase"]
        self.assertEqual((commas["before"], commas["after"]), (0, 4))
        self.assertEqual([(s["line"], s["added"]) for s in commas["sentences"]], [(1, 3), (3, 1)])
        self.assertEqual(commas["sentences"][0]["before"], "手紙を破った。")
        # 読点の節は確認候補の数と状態を変えない。
        self.assertEqual(result["candidate_count"], sum(len(b["checks"]) for b in result["blocks"]))
        text = self.run_diff(old, new, as_json=False)
        self.assertIn("■ 読点が増えた（地の文 0 → 4 個）", text)
        self.assertIn("元: 手紙を破った。", text)

    def test_comma_section_ignores_dialogue_documents_headings_and_small_changes(self):
        cases = [
            ("「行く」\n", "「行く、行く、行く、行く」\n"),
            ("＞了解\n", "＞了解、了解、了解、了解\n"),
            ("# 第一話\n　雨。\n", "# 第一話、二、三、四\n　雨。\n"),
            ("　手紙を破った。\n", "　手紙を、静かに、破った。\n"),
        ]
        for old, new in cases:
            with self.subTest(new=new):
                self.assertIsNone(self.run_diff(old, new)["comma_increase"])

    def test_brand_new_sentences_do_not_count_as_added_commas_to_an_original(self):
        result = self.run_diff("　雨が降った。\n", "　雨が降った。\n　駅前で、傘を、二本、買い、帰った。\n")
        self.assertEqual(result["comma_increase"]["sentences"], [])

    def test_person_words_absent_from_the_original_are_listed(self):
        old = "　戸が開いて、荷物が運び込まれた。\n「母さんには言わないで」\n　模様の皿を戻した。\n"
        new = "　戸が開いて、配達員が荷物を運び込んだ。\n「母さんには、言わないで。大丈夫、工夫する」\n　同様に、模様の皿を戻した。\n"
        result = self.run_diff(old, new)
        self.assertEqual([(r["line"], r["words"]) for r in result["added_persons"]], [(1, ["配達員"])])
        self.assertEqual(result["candidate_count"], sum(len(b["checks"]) for b in result["blocks"]))
        text = self.run_diff(old, new, as_json=False)
        self.assertIn("■ 原文にない人物の呼び名", text)
        self.assertIn("「配達員」", text)

    def test_person_words_already_in_the_original_or_unchanged_lines_are_quiet(self):
        for old, new in [("　千賀さんが来た。雨。\n", "　千賀さんが来た。雨だ。\n"),
                         ("　彼女は笑った。\n　雨。\n", "　彼女は笑った。\n　雨だ。\n"),
                         ("　兄が来た。\n", "　兄が来た。\n")]:
            with self.subTest(new=new):
                self.assertEqual(self.run_diff(old, new)["added_persons"], [])

    def test_output_is_utf8_even_when_environment_defaults_to_ascii(self):
        self.before.write_text("彼は来るかもしれない。", encoding="utf-8")
        self.after.write_text("彼は来る。", encoding="utf-8")
        for target in (self.after, self.root / "見つからない.md"):
            with self.subTest(target=target):
                result = subprocess.run(
                    [sys.executable, str(SCRIPT), str(self.before), str(target)],
                    env={**os.environ, "PYTHONIOENCODING": "ascii"},
                    capture_output=True, text=True, encoding="utf-8", check=False,
                )
                if target == self.after:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("推量・確信の表現", result.stdout)
                    self.assertIn("彼は来るかもしれない。", result.stdout)
                else:
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("エラー:", result.stderr)
                    self.assertIn("見つからない", result.stderr)
                self.assertNotIn("UnicodeEncodeError", result.stderr)


if __name__ == "__main__":
    unittest.main()
