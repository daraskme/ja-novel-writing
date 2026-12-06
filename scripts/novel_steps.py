#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""novel_steps.py -- 指示ファイルにあった決まった手順を 1 コマンドにまとめる（標準ライブラリのみ）。

どのサブコマンドも、既存のスクリプトを決まった順に呼ぶか、決まった形のファイルを作るだけで、
本文の出来は判定しない。原稿ファイルは書き換えず、外部にも送信しない。

  prep           章を書く直前。台帳検査（ledger_lint）→ FAIL が無ければコンテキストパック（build_context）
  saved          本文を保存した直後。機械検査（novel_lint）→ 字数の実測（count_chars）
  revised        改稿した直後。新しい稿の機械検査（novel_lint）→ 前の版との差分（novel_diff）
  review-inputs  校閲役に渡す work/chNNN.lint.txt（N・C・G・M 群）と work/chNNN.facts.md（登場人物の既出事実）
  ab             盲検 A/B の 2 版を X / Y に無作為に振り分けて複製する
  ext            外部モデルへ見せるフォルダ（request.md・manuscript.md・recap.md）を作る。送信はしない
  calc           数え上げの検算（字数・拍数・N 番目の字・回文・曜日・日数・年齢）
  overlap        文体模写の照合。見本と原稿に共通する 10 字の連なりを洗い出す

終了コード:
  prep           ledger_lint が 0 以外ならその値で止まる（パックは作らない）。通ったら build_context の値
  saved/revised  2 つの検査を両方実行し、novel_lint の値（FAIL あり = 1）。どちらかが実行エラーなら 2
  review-inputs / ab / ext / calc / overlap   0 = 成功 / 2 = 入力・実行エラー（overlap は一致があっても 0）
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import io
import json
import random
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_context  # noqa: E402
import count_chars  # noqa: E402
import ledger_lint  # noqa: E402
import novel_diff  # noqa: E402
import novel_lint  # noqa: E402

SKILL_DIR = Path(__file__).resolve().parent.parent
REQUEST_TEMPLATE = SKILL_DIR / "assets" / "templates" / "external-reader-request.md"
PROOF_GROUPS = "NCGM"          # 校閲に渡すのは表記・数え上げ・作品固有・メタ混入だけ（review-protocol.md 4）
PUNCT = re.compile(r"[\s　、。！？!?「」『』…―—・]")      # 約物と空白（字数の検算では数えない）
SMALL_KANA = re.compile(r"[ゃゅょぁぃぅぇぉゎャュョァィゥェォヮ]")  # 拗音の小書きは前の字と合わせて 1 拍
WEEKDAYS = "月火水木金土日"


class StepError(Exception):
    """入力が足りない・読めない。終了コード 2。"""


def section(title: str) -> None:
    print(f"\n===== {title} =====", flush=True)


# --------------------------------------------------------------------------
# prep / saved / revised: 既存スクリプトを決まった順に呼ぶ
# --------------------------------------------------------------------------
def cmd_prep(args, rest) -> int:
    base = ["--project", args.project, "--chapter", str(args.chapter)]
    section(f"1/2 台帳検査 ledger_lint.py {' '.join(base)}")
    code = ledger_lint.main(base)
    if code != 0:
        print("\n台帳検査が通っていない（FAIL か実行エラー）。直してからもう一度実行する。パックは作っていない。")
        return code
    section(f"2/2 コンテキストパック build_context.py {' '.join(base + rest)}")
    return build_context.main(base + rest)


def cmd_saved(args, rest) -> int:
    section(f"1/2 機械検査 novel_lint.py {args.file} {' '.join(rest)}".rstrip())
    lint_code = novel_lint.main([args.file] + rest)
    section(f"2/2 字数の実測 count_chars.py {args.file}")
    count_code = count_chars.main([args.file])
    return 2 if 2 in (lint_code, count_code) else lint_code


def cmd_revised(args, rest) -> int:
    section(f"1/2 機械検査（新しい稿）novel_lint.py {args.after} {' '.join(rest)}".rstrip())
    lint_code = novel_lint.main([args.after] + rest)
    section(f"2/2 前の版との差分 novel_diff.py {args.before} {args.after}")
    diff_code = novel_diff.main([args.before, args.after])
    return 2 if 2 in (lint_code, diff_code) else lint_code


# --------------------------------------------------------------------------
# review-inputs: 校閲役に渡す 2 ファイル
# --------------------------------------------------------------------------
def chapter_cast(project, n: int) -> list:
    """build_context.py と同じ決め方: 章ビートの characters と、各場面の characters。"""
    beat = project.beats.get(n)
    if beat is None:
        raise StepError(f"plot/beats/{ledger_lint.chapter_id(n)}.toml が無い。登場人物を決められない")
    return list(dict.fromkeys(list(beat.get("characters", []) or []) +
                              [c for s in beat.get("scenes", []) or [] for c in (s.get("characters") or [])]))


def cmd_review_inputs(args, rest) -> int:
    root = Path(args.project)
    if not (root / "novel.toml").is_file():
        raise StepError(f"{root} に novel.toml が無い。--project を確かめる")
    cid = ledger_lint.chapter_id(args.chapter)
    manuscript = root / "manuscript" / f"{cid}.md"
    if not manuscript.is_file():
        raise StepError(f"{manuscript.as_posix()} が無い")
    try:
        project = ledger_lint.load_project(root)
    except SystemExit as exc:
        raise StepError(str(exc.code)) from exc
    cast = chapter_cast(project, args.chapter)
    work = root / "work"
    work.mkdir(parents=True, exist_ok=True)

    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        lint_code = novel_lint.main([str(manuscript), "--project", str(root), "--only", PROOF_GROUPS])
    if lint_code == 2:
        raise StepError("novel_lint.py が実行エラーで終わった（上のメッセージを確かめる）")
    lint_path = work / f"{cid}.lint.txt"
    lint_path.write_text(buffer.getvalue(), encoding="utf-8", newline="\n")

    facts_file = root / "canon" / "facts.jsonl"
    picked = []
    if facts_file.is_file():
        for line in ledger_lint.read_text(facts_file).splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue          # 壊れた行は ledger_lint.py（E01）が知らせる
            if isinstance(row, dict) and set(row.get("chars") or []) & set(cast):
                picked.append(line)
    facts_path = work / f"{cid}.facts.md"
    head = (f"# 既出事実の抜粋 {cid}（校閲用）\n\n"
            f"canon/facts.jsonl のうち、この章の登場人物（{'、'.join(cast) or 'なし'}）に関わる行。"
            "proposed（作者未承認）も含む。\n\n")
    body = "```jsonl\n" + "\n".join(picked) + "\n```\n" if picked else "（該当する行なし）\n"
    facts_path.write_text(head + body, encoding="utf-8", newline="\n")

    print(f"作成: {lint_path.as_posix()}（novel_lint.py --only {PROOF_GROUPS}。FAIL {'あり' if lint_code == 1 else 'なし'}）")
    print(f"作成: {facts_path.as_posix()}（{len(picked)} 行）")
    return 0


# --------------------------------------------------------------------------
# ab: 2 版を X / Y に振り分ける
# --------------------------------------------------------------------------
def cmd_ab(args, rest) -> int:
    old, new = Path(args.old), Path(args.new)
    for p in (old, new):
        if not p.is_file():
            raise StepError(f"{p} が無い")
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{args.name}." if args.name else ""
    label_new = random.choice("XY")          # 親が決めると「新版を後に置く」癖が出る
    label_old = "Y" if label_new == "X" else "X"
    targets = {label_old: old, label_new: new}
    for label in "XY":
        shutil.copyfile(targets[label], out / f"{stem}{label}.md")
    print(f"作成: {(out / f'{stem}X.md').as_posix()} / {(out / f'{stem}Y.md').as_posix()}")
    print(f"対応（読者役には渡さない。判定が返ってから reviews/ の ab 記録に書く）: "
          f"X = {'新版' if label_new == 'X' else '前の版'}（{targets['X'].as_posix()}） / "
          f"Y = {'新版' if label_new == 'Y' else '前の版'}（{targets['Y'].as_posix()}）")
    return 0


# --------------------------------------------------------------------------
# ext: 外部モデルへ見せるフォルダ
# --------------------------------------------------------------------------
def cmd_ext(args, rest) -> int:
    manuscript = Path(args.manuscript)
    recap = Path(args.recap) if args.recap else None
    for p in (manuscript, recap, REQUEST_TEMPLATE):
        if p is not None and not p.is_file():
            raise StepError(f"{p} が無い")
    out = Path(args.out_dir)
    if out.exists() and any(out.iterdir()):
        raise StepError(f"{out.as_posix()} は空ではない。見せる物だけを入れるので、新しい場所を指定する")
    out.mkdir(parents=True, exist_ok=True)
    request = ledger_lint.strip_html_comments(REQUEST_TEMPLATE.read_text(encoding="utf-8")).lstrip("\n")
    optional = {
        "{RECAP_LINE}": "先に recap.md（ここまでのあらすじ）を読んでください。" if recap else None,
        "{GENRE_LINE}": f"ジャンル: {args.genre}" if args.genre else None,
    }
    lines = []
    for line in request.splitlines():
        key = line.strip()
        if key in optional:
            if optional[key] is not None:
                lines.append(optional[key])
            continue
        lines.append(line)
    (out / "request.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    shutil.copyfile(manuscript, out / "manuscript.md")
    made = ["request.md", "manuscript.md"]
    if recap:
        shutil.copyfile(recap, out / "recap.md")
        made.append("recap.md")
    print(f"作成: {out.as_posix()}/（{'、'.join(made)}）")
    print("まだ何も送っていない。外部モデルに渡すのは、ユーザーの同意を得てから（review-protocol.md 12）。")
    return 0


# --------------------------------------------------------------------------
# calc: 数え上げの検算
# --------------------------------------------------------------------------
def parse_date(text: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(text)
    except ValueError as exc:
        raise StepError(f"日付 {text} を読めない、または存在しない日付。YYYY-MM-DD で書く") from exc


def cmd_calc(args, rest) -> int:
    values = args.values
    if args.kind == "chars":
        for s in values:
            print(f"{s}\t{len(PUNCT.sub('', s))} 字（約物と空白を除く）")
    elif args.kind == "morae":
        for s in values:
            print(f"{s}\t{len(SMALL_KANA.sub('', PUNCT.sub('', s)))} 拍（かなだけの語として。漢字は読みをかなに開いて渡す）")
    elif args.kind == "nth":
        if len(values) != 2 or not values[1].isdigit() or not 1 <= int(values[1]) <= len(values[0]):
            raise StepError("nth は「語 N」の形で、N は 1 から語の長さまで")
        print(f"{values[0]} の {values[1]} 番目\t{values[0][int(values[1]) - 1]}")
    elif args.kind == "palindrome":
        for s in values:
            print(f"{s}\t{'回文' if s == s[::-1] else '回文ではない'}（逆から読むと {s[::-1]}）")
    elif args.kind == "date":
        for s in values:
            d = parse_date(s)
            print(f"{s}\t{d.strftime('%A')}（{WEEKDAYS[d.weekday()]}曜日）")
    elif args.kind == "days":
        if len(values) != 2:
            raise StepError("days は日付を 2 つ渡す")
        a, b = parse_date(values[0]), parse_date(values[1])
        print(f"{values[0]} → {values[1]}\t{(b - a).days} 日")
    elif args.kind == "age":
        if len(values) != 2:
            raise StepError("age は「生年月日 作中の日付」の 2 つを渡す")
        born, on = parse_date(values[0]), parse_date(values[1])
        if on < born:
            raise StepError("作中の日付が生年月日より前")
        age = on.year - born.year - ((on.month, on.day) < (born.month, born.day))
        print(f"{values[0]} 生まれ、{values[1]} 時点\t満 {age} 歳")
    return 0


# --------------------------------------------------------------------------
# overlap: 見本と原稿に共通する文字の連なり（style-sheet.md 8.2 手順 8）
# --------------------------------------------------------------------------
OVERLAP_N, OVERLAP_SHOW = 10, 40


def cmd_overlap(args, rest) -> int:
    texts = []
    for name in (args.sample, args.manuscript):
        path = Path(name)
        if not path.is_file():
            raise StepError(f"{path} が無い")
        texts.append(re.sub(r"\s", "", path.read_text(encoding="utf-8-sig")))
    a, b = texts
    n = OVERLAP_N
    grams = {a[i:i + n] for i in range(len(a) - n + 1)}
    hits = sorted({b[i:i + n] for i in range(len(b) - n + 1)} & grams)
    print(f"共通する {n} 字の連なり: {len(hits)} 件" + (f"（先頭 {OVERLAP_SHOW} 件を表示）" if len(hits) > OVERLAP_SHOW else ""))
    for h in hits[:OVERLAP_SHOW]:
        print(h)
    if hits:
        print("慣用句と定型の言い回し以外の一致があれば、その文を書き直す。")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 allow_abbrev=False)
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("prep", allow_abbrev=False, help="台帳検査 → コンテキストパック",
                       description="ledger_lint.py --project DIR --chapter N を実行し、FAIL も実行エラーも無ければ "
                                   "build_context.py --project DIR --chapter N を実行する。ここに無い引数"
                                   "（--budget、--allow-missing など）は build_context.py へ渡す。")
    p.add_argument("--project", default=".")
    p.add_argument("--chapter", type=int, required=True)
    p.set_defaults(func=cmd_prep, passthrough=True)

    p = sub.add_parser("saved", allow_abbrev=False, help="novel_lint → count_chars",
                       description="保存した本文に novel_lint.py と count_chars.py を続けて実行する。"
                                   "FILE のあとの引数（--project、--profile、--length、--range など）は novel_lint.py へ渡す。")
    p.add_argument("file")
    p.set_defaults(func=cmd_saved, passthrough=True)

    p = sub.add_parser("revised", allow_abbrev=False, help="novel_lint（新しい稿）→ novel_diff",
                       description="改稿した稿に novel_lint.py を実行し、続けて前の版との novel_diff.py を実行する。"
                                   "記録は残さない（残すなら novel_check.py run）。残りの引数は novel_lint.py へ渡す。")
    p.add_argument("before")
    p.add_argument("after")
    p.set_defaults(func=cmd_revised, passthrough=True)

    p = sub.add_parser("review-inputs", allow_abbrev=False, help="校閲役に渡す lint 出力と既出事実の抜粋を作る",
                       description="work/chNNN.lint.txt（novel_lint.py --only NCGM の出力）と work/chNNN.facts.md"
                                   "（canon/facts.jsonl のうち、章ビートの登場人物に関わる行。proposed も含む）を作る。"
                                   "同名のファイルがあれば作り直す。")
    p.add_argument("--project", default=".")
    p.add_argument("--chapter", type=int, required=True)
    p.set_defaults(func=cmd_review_inputs, passthrough=False)

    p = sub.add_parser("ab", allow_abbrev=False, help="盲検 A/B の 2 版を X / Y に無作為に振り分ける",
                       description="前の版と新版を OUT_DIR/[NAME.]X.md と Y.md に複製する。どちらが X かは乱数で決め、"
                                   "対応を標準出力に出す（ファイルには残さない）。同名の複製があれば作り直す。")
    p.add_argument("old", help="前の版")
    p.add_argument("new", help="新版")
    p.add_argument("--out-dir", default="work/ab")
    p.add_argument("--name", default="", help="ファイル名の頭（例: ch012）。省けば X.md / Y.md")
    p.set_defaults(func=cmd_ab, passthrough=False)

    p = sub.add_parser("ext", allow_abbrev=False, help="外部モデルへ見せるフォルダを作る（送信はしない）",
                       description="OUT_DIR に request.md（読者として読んでもらう依頼文）、manuscript.md（原稿の複製）、"
                                   "あれば recap.md を作る。OUT_DIR は新規か空であること。送信はしない。")
    p.add_argument("manuscript")
    p.add_argument("--out-dir", required=True, help="例: work/ext/ch012")
    p.add_argument("--recap", help="連載のみ。既読範囲のあらすじ")
    p.add_argument("--genre", help="題名やタグから読者が知りうるジャンルの呼び名")
    p.set_defaults(func=cmd_ext, passthrough=False)

    p = sub.add_parser("calc", allow_abbrev=False, help="数え上げの検算",
                       formatter_class=argparse.RawDescriptionHelpFormatter,
                       description="本文で数を言う前後に確かめる。\n"
                                   "  chars 語…           約物と空白を除いた字数\n"
                                   "  morae かな…         拍数（かなだけの語。拗音の小書きは前の字と 1 拍、促音・長音・撥音は各 1 拍）\n"
                                   "  nth 語 N            N 番目の字（頭文字は 1）\n"
                                   "  palindrome 語…      回文かどうか\n"
                                   "  date YYYY-MM-DD…    曜日（存在しない日付はエラー）\n"
                                   "  days 日付 日付       経過日数\n"
                                   "  age 生年月日 日付    その日の満年齢")
    p.add_argument("kind", choices=["chars", "morae", "nth", "palindrome", "date", "days", "age"])
    p.add_argument("values", nargs="+")
    p.set_defaults(func=cmd_calc, passthrough=False)

    p = sub.add_parser("overlap", allow_abbrev=False, help="見本と原稿に共通する 10 字の連なりを洗い出す",
                       description="文体模写の照合。空白と改行を除いた見本と原稿に共通する 10 字の連なりの件数と、"
                                   "先頭 40 件を出す。慣用句かどうかは判定しない。")
    p.add_argument("sample", help="見本")
    p.add_argument("manuscript", help="書いた原稿")
    p.set_defaults(func=cmd_overlap, passthrough=False)
    return ap


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args, rest = parser.parse_known_args(argv)
    if rest and not args.passthrough:
        parser.error("余分な引数: " + " ".join(rest))
    try:
        return args.func(args, rest)
    except StepError as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2
    except (OSError, UnicodeError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
