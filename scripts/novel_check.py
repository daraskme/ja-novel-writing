#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""保存済みの推敲前後に lint・diff を実行し、提出する稿との一致を確認する。

run 原文 修正文 --record 記録.json / verify 修正文 --record 記録.json
記録先は新規ファイルに限る。原稿は変更せず、外部にも送信しない。
終了コード: 0=実行・照合完了、1=記録と不一致、2=入力・実行エラー。
lint の FAIL を含む候補は修正命令ではないため終了コードに反映しない。
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import novel_diff
import novel_lint


ROOT = Path(__file__).resolve().parent
FORMAT = "novel-check"
VERSION = 1
NOTICE = "検査した稿との一致だけを確認します。意味保持、品質、指摘の処置、人の承認は証明しません。"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encoded(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def fingerprint(path: Path) -> dict:
    return {"path": str(path.resolve()), "sha256": digest(path.read_bytes())}


def dependencies(project: Path | None) -> dict:
    # 実際に呼ぶコードと、lint が読む辞書・閾値・作品設定だけを固定する。
    paths = [ROOT / name for name in ("novel_check.py", "novel_lint.py", "novel_diff.py",
                                      "data/lexicon.json", "data/thresholds.json")]
    if project:
        paths += [project / name for name in ("novel.toml", "style/lint.json", "style/glossary.toml")]
    return {str(p.resolve()): digest(p.read_bytes()) if p.is_file() else None for p in paths}


def manuscript(path: Path) -> tuple[dict, str]:
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    return {"path": str(path.resolve()), "sha256": digest(raw)}, text


def run(args) -> dict:
    project = Path(args.project).resolve() if args.project else None
    if project and not project.is_dir():
        raise ValueError("--project は既存のディレクトリを指定してください")
    before, old = manuscript(Path(args.before))
    after, new = manuscript(Path(args.after))
    inputs = dependencies(project)
    cfg = novel_lint.Config(args.profile, args.length, project)
    if args.emotion_naming:
        cfg.emotion_naming = args.emotion_naming
    cfg.finalize()
    stats, hits = novel_lint.lint_text(new, cfg)
    diff = novel_diff.compare_texts(old, new)
    diff.update(before_path=before["path"], after_path=after["path"])
    if (fingerprint(Path(args.before)) != before or fingerprint(Path(args.after)) != after
            or dependencies(project) != inputs):
        raise ValueError("検査中に原稿または設定が変わりました。保存後に再実行してください")
    record = {
        "format": FORMAT, "format_version": VERSION, "status": "recorded",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "before": before, "after": after, "dependencies": inputs,
        "config": {"project": str(project) if project else None, "profile": cfg.profile,
                   "length": cfg.length, "emotion_naming": cfg.emotion_naming},
        "lint": {"stats": stats, "hits": hits, "notes": cfg.notes}, "diff": diff,
        "notice": NOTICE,
    }
    record["record_sha256"] = digest(encoded(record))
    # x は既存ファイルとシンボリックリンクを拒否する。原稿を記録で上書きしない。
    serialized = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
    with Path(args.record).open("x", encoding="utf-8") as handle:
        handle.write(serialized)
    return record


def read_record(path: Path) -> dict:
    record = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(record, dict):
        raise ValueError("記録の形式が違います")
    checksum = record.get("record_sha256")
    payload = {k: v for k, v in record.items() if k != "record_sha256"}
    if (record.get("format") != FORMAT or record.get("format_version") != VERSION
            or record.get("status") != "recorded" or checksum != digest(encoded(payload))):
        raise ValueError("記録の形式または内容が変わっています。run を実行し直してください")
    # 手で短縮した記録や別用途の JSON を、検査済みとは扱わない。
    for key in ("before", "after"):
        if not isinstance(record.get(key), dict) or not all(
                isinstance(record[key].get(field), str) for field in ("path", "sha256")):
            raise ValueError("原稿の記録が欠けています")
    if (not isinstance(record.get("lint"), dict) or not isinstance(record["lint"].get("hits"), list)
            or not isinstance(record.get("diff"), dict) or not isinstance(record["diff"].get("blocks"), list)
            or not isinstance(record.get("dependencies"), dict) or not isinstance(record.get("config"), dict)):
        raise ValueError("lint・diff・設定の記録が欠けています")
    if "project" not in record["config"]:
        raise ValueError("作品設定の記録が欠けています")
    project = record["config"]["project"]
    if project is not None and (not isinstance(project, str) or not Path(project).is_absolute()):
        raise ValueError("作品設定のパスが不正です")
    return record


def verify(args) -> dict:
    record = read_record(Path(args.record))
    mismatches = []
    after = Path(args.after)
    if str(after.resolve()) != record["after"]["path"]:
        mismatches.append("after_path_changed")
    for key, path in (("before", Path(record["before"]["path"])), ("after", after)):
        if not path.is_file():
            mismatches.append(key + "_missing")
        elif fingerprint(path)["sha256"] != record[key]["sha256"]:
            mismatches.append(key + "_changed")
    project = record["config"]["project"]
    if dependencies(Path(project) if project else None) != record["dependencies"]:
        mismatches.append("dependencies_changed")
    return {"status": "stale" if mismatches else "matched", "mismatches": mismatches,
            "record": str(Path(args.record).resolve()), "notice": NOTICE}


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("run", help="lint・diff を実行して記録する", allow_abbrev=False)
    create.add_argument("before", help="保存した原文")
    create.add_argument("after", help="提出予定の修正文")
    create.add_argument("--profile", choices=("bungei", "entertainment", "web"))
    create.add_argument("--length", choices=("flash", "short", "long"))
    create.add_argument("--project")
    create.add_argument("--emotion-naming", choices=("restrained", "balanced", "direct"))
    check = commands.add_parser("verify", help="原稿・検査コード・設定の一致を確認する", allow_abbrev=False)
    check.add_argument("after", help="run と同じパスの提出原稿")
    for sub in (create, check):
        sub.add_argument("--record", required=True, help="記録 JSON のパス（run は新規の名前）")
        sub.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = run(args) if args.command == "run" else verify(args)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == "run":
            cfg = SimpleNamespace(**result["config"])
            print(novel_lint.render(args.after, result["lint"]["stats"], result["lint"]["hits"], cfg, 4, True, None))
            print(novel_diff.render(result["diff"]))
            print(f"検査記録: {args.record}\n{NOTICE}")
        else:
            print("記録と一致しました。" if result["status"] == "matched" else
                  "記録と一致しません: " + ", ".join(result["mismatches"]))
            print(NOTICE)
        return 1 if result["status"] == "stale" else 0
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
