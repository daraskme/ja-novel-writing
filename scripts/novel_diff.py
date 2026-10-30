#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""推敲前後の原稿を読み比べ、意味の確認が必要な変更箇所を示す。

標準ライブラリだけで動作し、入力ファイルは変更しない。
正規表現で意味の保持は保証できない。すべての変更ブロックを表示し、
推量・否定・条件・数値・文の働き・因果・状態・引用・作中文書の表層変化を示す。
別の節で、地の文の読点が増えた文と、原文のどこにも無い人物の呼び名を挙げる（候補数には入れない）。
終了コード: 0 = 比較完了（候補の有無によらない）/ 2 = 入力・実行エラー。
"""
from __future__ import annotations

import argparse
from collections import Counter
import difflib
import json
from pathlib import Path
import re
import sys


NOTICE = [
    "正規表現による確認候補です。意味の保持・変化や修正の正誤は判定しません。",
    "候補がなくても、変更箇所を前後と読み比べ、語順・主体・否定の対象・条件・数量・人物の声を確かめてください。",
    "語の移動や段落の分割・結合だけでも候補になります。表示した表層語には見落とし・誤検出があり、引用を台詞や書名とは確定しません。",
]
NUM = r"[〇零一二三四五六七八九十百千万億兆]+"
UNIT = r"(?:文字|時間|週間|か月|ヶ月|メートル|センチ|キロ|グラム|人|名|個|枚|本|通|冊|台|匹|羽|軒|件|回|歳|才|円|秒|分|時|日|月|年|拍|音|字|つ|割|倍|[%％]|mm|cm|km|kg|m|g)"
SIGNALS = {
    "speculation": ("推量・確信の表現", re.compile(
        r"かも(?:しれ|知れ)(?:ませんでした|なかった|ない|ません)|だろう|でしょう|らしい|らしかった|"
        r"よう(?:だった|だ|です)|みたい|はず|おそらく|恐らく|たぶん|多分")),
    "negation": ("否定の表現", re.compile(
        r"では(?:なかった|ない)|じゃ(?:なかった|ない)|ありません(?:でした)?|"
        r"ません(?:でした)?|なければ|なかった|ない|なく|せず|せぬ|できず|できぬ")),
    "condition": ("条件の表現", re.compile(r"もし(?:も)?|なら(?:ば)?|なければ|[れけ]ば|たら|場合")),
    "number": ("数値らしい表記", re.compile(
        rf"[0-9０-９]+(?:[.,．，:：][0-9０-９]+)*(?:{UNIT})?|{NUM}{UNIT}|"
        rf"(?<![ぁ-んァ-ヶ一-龥々]){NUM}(?![ぁ-んァ-ヶ一-龥々])")),
    "speech_act": ("問い・依頼・意向・評価の手掛かり", re.compile(
        r"[？?]|ください|下さい|ましょう|つもり|約束|"
        r"と思(?:った|う|います)|と考え(?:た|る|ます)|まるで")),
    "causal": ("因果・目的の手掛かり", re.compile(
        r"だから|なので|そのため|おかげで|せいで|ために|を合図に")),
    "state": ("継続・完了・未完了の手掛かり", re.compile(
        r"まだ|すでに|既に|もう|未開封|未着|未定|保留")),
}
LABELS = {kind: label for kind, (label, _) in SIGNALS.items()}
LABELS.update(quote="引用を含む行", document="全角 ＞ で明示した作中文書")
PAIRS = {"「": "」", "『": "』"}
# 人物を指す語の表層。敬称つきの呼び名、続柄、役職・職業、三人称。名だけの人物（エマ、千賀）は拾えない。
# 「大丈夫」「工夫」の夫は人物ではないので除く。
PERSON = re.compile(
    r"[一-龥々ァ-ヶー]{1,6}(?:さん|くん|君|ちゃん|さま|先生|先輩)|おじさん|おばさん|おじいさん|おばあさん|"
    r"おじいちゃん|おばあちゃん|祖父|祖母|叔父|叔母|伯父|伯母|義父|義母|義兄|義姉|義弟|義妹|"
    r"父|母|兄|姉|弟|妹|(?<![丈工])夫|妻|息子|娘|孫|"
    r"店長|店主|店員|上司|部長|課長|係長|社長|主任|同僚|部下|医者|医師|看護師|警官|巡査|刑事|駅員|"
    r"運転手|車掌|配達員|管理人|大家|住職|女将|番頭|客(?!観)|教師|担任|校長|生徒|隣人|"
    r"彼女|彼ら|彼|あの人|あいつ|誰か")
QUOTED = re.compile(r"「[^「」]*」|『[^『』]*』")
COMMAS = re.compile(r"[、，]")
SENTENCE_END = re.compile(r"(?<=[。！？!?])")
COMMA_MIN_INCREASE = 3
COMMA_MAX_SENTENCES = 5


def source_lines(text: str) -> list[str]:
    """先頭 BOM と改行コードだけを正規化する。空白・ルビ・傍点は残す。"""
    if text.startswith("\ufeff"):
        text = text[1:]
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    # 最終行の改行の有無だけは比較しない。途中と末尾の空行は保持する。
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def quote_lines(lines: list[str]) -> set[int]:
    """複数行の引用と閉じ忘れも含め、括弧内にかかる行を原文のまま拾う。"""
    found, stack = set(), []
    for number, line in enumerate(lines, 1):
        if stack:
            found.add(number)
        for char in line:
            if char in PAIRS:
                found.add(number)
                stack.append(PAIRS[char])
            elif char in PAIRS.values():
                found.add(number)
                if stack and stack[-1] == char:
                    stack.pop()
    return found


def line_records(lines: list[str], start: int, end: int) -> list[dict]:
    return [{"line": i + 1, "text": lines[i]} for i in range(start, end)]


def side(lines: list[str], start: int, end: int) -> dict:
    """挿入・削除の空側に架空の行番号を振らず、実在する隣接行を示す。"""
    return {
        "range": [start + 1, end] if start < end else None,
        "lines": line_records(lines, start, end),
        "context_before": line_records(lines, max(0, start - 1), start),
        "context_after": line_records(lines, end, min(len(lines), end + 1)),
    }


def evidence(rows: list[dict], quoted: set[int]) -> dict:
    result = {kind: [] for kind in LABELS}
    for row in rows:
        speculation = list(SIGNALS["speculation"][1].finditer(row["text"]))
        for kind, (_, pattern) in SIGNALS.items():
            matches = [m.group(0) for m in pattern.finditer(row["text"])
                       if not (kind in ("negation", "condition") and
                               any(s.start() <= m.start() and m.end() <= s.end() for s in speculation))]
            # 「かもしれない」の「ない」「もし」は、独立した否定や条件に重ねて数えない。
            if matches:
                result[kind].append({**row, "matches": matches})
        if row["line"] in quoted:
            result["quote"].append({**row, "matches": [row["text"]]})
        # \\＞ と ＼＞ は本文の記号。行頭の ＞ だけが文書の明示記法。
        if row["text"].startswith("＞"):
            result["document"].append({**row, "matches": [row["text"]]})
    return result


def review_checks(before: dict, after: dict) -> list[dict]:
    checks = []
    for kind, label in LABELS.items():
        old, new = before[kind], after[kind]
        # 行番号だけの移動は無視する。原文行を含めて比べるので、同数の否定や
        # 数字が別の人物に付け替わった場合も、全体の数の相殺で見失わない。
        old_context = [(r["text"], r["matches"]) for r in old]
        new_context = [(r["text"], r["matches"]) for r in new]
        if old_context == new_context:
            continue
        old_counts = Counter(m for r in old for m in r["matches"])
        new_counts = Counter(m for r in new for m in r["matches"])
        checks.append({
            "kind": kind, "label": label, "before": old, "after": new,
            "removed": list((old_counts - new_counts).elements()),
            "added": list((new_counts - old_counts).elements()),
            "message": "表層語・文面の増減、順序、前後関係を照合してください。移動や改行だけの場合もあります。",
        })
    return checks


def narration(line: str) -> str:
    """地の文だけを残す。台詞・引用の中、見出し、行頭 ＞ の作中文書の読点は数えない。"""
    if line.startswith("＞") or re.match(r"[ \t　]*#", line):
        return ""
    previous = None
    while previous != line:
        previous, line = line, QUOTED.sub("", line)
    return line


def sentences(rows: list[dict]) -> list[tuple[int, str]]:
    return [(r["line"], s.strip(" \t　")) for r in rows
            for s in SENTENCE_END.split(narration(r["text"])) if s.strip(" \t　")]


def comma_increase(old: list[str], new: list[str], blocks: list[dict]) -> dict | None:
    """地の文の読点が COMMA_MIN_INCREASE 個以上増えたとき、増えた文を元の文と並べる。
    文をつないだ・語順を変えた結果の読点も含む。働いている読点かどうかは判定しない。"""
    total_old = sum(len(COMMAS.findall(narration(t))) for t in old)
    total_new = sum(len(COMMAS.findall(narration(t))) for t in new)
    if total_new - total_old < COMMA_MIN_INCREASE:
        return None
    found = []
    for block in blocks:
        earlier = sentences(block["before"]["lines"])
        for line, text in sentences(block["after"]["lines"]):
            # 同じ置き換えの塊の中で、いちばん似た元の文と比べる。新しく書いた文（似た文がない）は数えない。
            score, source = max(((difflib.SequenceMatcher(None, s, text, autojunk=False).ratio(), s)
                                 for _, s in earlier), default=(0.0, ""))
            added = len(COMMAS.findall(text)) - len(COMMAS.findall(source))
            if score >= 0.5 and added > 0:
                found.append({"line": line, "before": source, "after": text, "added": added})
    found.sort(key=lambda item: (-item["added"], item["line"]))
    return {"before": total_old, "after": total_new, "sentences": found[:COMMA_MAX_SENTENCES],
            "message": "文をつないだ所の読点は、因果・条件・逆接・並列の切れ目か、誤読を防ぐかを見る。"
                       "短い主題・主語・目的語のすぐあとの読点は、外して読めるか原文と比べる。"
                       "書き手が間として置いた読点は残す。"}


def added_persons(old: list[str], blocks: list[dict]) -> list[dict]:
    """書き換えた行に出た人物の呼び名のうち、原文のどこにも無いものを挙げる。"""
    source = "\n".join(old)
    found = []
    for block in blocks:
        for row in block["after"]["lines"]:
            words = list(dict.fromkeys(m.group(0) for m in PERSON.finditer(row["text"])
                                       if m.group(0) not in source))
            if words:
                found.append({**row, "words": words})
    return found


def compare_texts(before: str, after: str) -> dict:
    old, new = source_lines(before), source_lines(after)
    old_quoted, new_quoted = quote_lines(old), quote_lines(new)
    blocks = []
    for kind, a, b, c, d in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if kind == "equal":
            continue
        left, right = side(old, a, b), side(new, c, d)
        checks = review_checks(evidence(left["lines"], old_quoted), evidence(right["lines"], new_quoted))
        blocks.append({"kind": kind, "before": left, "after": right, "checks": checks})
    count = sum(len(block["checks"]) for block in blocks)
    status = "unchanged" if not blocks else "changed_with_signals" if count else "changed_without_signals"
    # 次の 2 つは推敲の癖を見る節で、candidate_count と status には入れない。
    return {"changed": bool(blocks), "status": status, "candidate_count": count,
            "blocks": blocks, "notice": list(NOTICE),
            "comma_increase": comma_increase(old, new, blocks),
            "added_persons": added_persons(old, blocks)}


def range_label(span: list[int] | None) -> str:
    if span is None:
        return "該当行なし"
    return f"{span[0]} 行" if span[0] == span[1] else f"{span[0]}〜{span[1]} 行"


def render(result: dict) -> str:
    out = [f"推敲差分: {result['before_path']} → {result['after_path']}", "", *result["notice"], ""]
    if not result["changed"]:
        out.append("変更なし（先頭 BOM・改行コード・最終行の改行の有無は比較から除外）。")
    names = {"insert": "追加", "delete": "削除", "replace": "置換"}
    for number, block in enumerate(result["blocks"], 1):
        out.append(f"{number}. {names[block['kind']]}: 旧 {range_label(block['before']['range'])} → 新 {range_label(block['after']['range'])}")
        for key, label, mark in (("before", "旧", "-"), ("after", "新", "+")):
            part = block[key]
            out.append(f"  {label}原稿（空白の印は周辺文脈、{mark} は変更行）:")
            out.extend(f"    {r['line']} | {r['text']}" for r in part["context_before"])
            out.extend(f"  {mark} {r['line']} | {r['text']}" for r in part["lines"])
            if not part["lines"]:
                out.append("    （該当行なし）")
            out.extend(f"    {r['line']} | {r['text']}" for r in part["context_after"])
        if not block["checks"]:
            out.append("  [要確認] 全文の照合: 特定の表層語の候補はありません。語順・主体などを原文と照合してください。")
        for check in block["checks"]:
            counts = [sum(len(r["matches"]) for r in check[k]) for k in ("before", "after")]
            out.append(f"  [要確認] {check['label']}: 旧 {counts[0]} → 新 {counts[1]} 箇所。")
            if check["kind"] not in ("quote", "document"):
                for key, label in (("removed", "減った表層語"), ("added", "増えた表層語")):
                    if check[key]:
                        out.append(f"    {label}: " + "、".join(f"「{v}」" for v in check[key]))
            out.append("    " + check["message"])
        out.append("")
    commas = result.get("comma_increase")
    if commas:
        out.append(f"■ 読点が増えた（地の文 {commas['before']} → {commas['after']} 個）")
        out.append("  " + commas["message"])
        for item in commas["sentences"]:
            out.append(f"  新 {item['line']} 行（+{item['added']}）: {item['after']}")
            out.append(f"    元: {item['before']}")
        out.append("")
    persons = result.get("added_persons")
    if persons:
        out.append("■ 原文にない人物の呼び名")
        out.append("  原文のどこにも出てこない呼び名です。新しい人物や動作主を足していないか、"
                   "同じ人物の呼び方を替えただけなら呼称表どおりかを確かめる。")
        for row in persons:
            out.append(f"  新 {row['line']} 行: " + "、".join(f"「{w}」" for w in row["words"]) + f" | {row['text']}")
        out.append("")
    return "\n".join(out).rstrip()


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", help="推敲前の UTF-8 原稿")
    parser.add_argument("after", help="推敲後の UTF-8 原稿")
    parser.add_argument("--json", action="store_true", help="差分・原文行・確認候補を JSON で出す")
    args = parser.parse_args(argv)
    try:
        old = Path(args.before).read_text(encoding="utf-8")
        new = Path(args.after).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        print(f"エラー: 原稿を UTF-8 で読み込めません: {exc}", file=sys.stderr)
        return 2
    result = compare_texts(old, new)
    result.update(before_path=str(Path(args.before)), after_path=str(Path(args.after)))
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else render(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
