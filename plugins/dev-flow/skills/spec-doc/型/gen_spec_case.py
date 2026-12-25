#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gen_spec_case.py — 型パッケージから案件インスタンスを起こす（手コピーの機械化・MAJ-04 Part4）
================================================================================================
目的：「フォルダ全体をコピー→置換」という手作業を廃し、型-層と案件-層の境界を
      生成の瞬間に marker で刻む。案件は checker/ルールブック/型marker を持たず
      canonical を参照実行する（Codex「コピーにチェッカーも入る」穴を閉じる）。

やること:
  1. 型dir（既定 = このファイルの在処 canonical）の NN_*.md と templates/ だけを case-dir へコピー。
     - check_spec_doc.py / 型ルールブック.md / _spec-template.json / test_*.py / _spec-check-config.schema.json
       は **コピーしない**（canonical に留める＝案件は参照実行）。
  2. `_spec-instance.json`（生成 manifest=出自）を書く:
       kind=instance / case="〔案件名〕"（後で置換）/ generated_from={型の version+manifest_hash} /
       generated_at / adopted_docs=[コピーした NN 番号] / na_docs={}（後埋め）。
  3. fail-close:
     - 型dir に _spec-template.json（stamp 済）が無ければ拒否（未 stamp の型から生成しない）。
     - case-dir が型dir と同一（canonical 上書き）なら拒否（型を汚さない）。
     - case-dir に既に NN_*.md が在れば拒否（誤上書き防止・--force で明示上書き）。

使い方:
   python3 gen_spec_case.py <case-dir> [--from <型dir>] [--force]
   echo $?   # 0=生成OK / 2=引数・前提エラー

生成後の流れ: case-dir を埋める（〔〕を全置換・_spec-instance.json の case 名も置換・
   _spec-input.json〔出自 manifest〕を別途 author）→ 案件モードで seal:
     python3 <canonical>/check_spec_doc.py <case-dir> --lock
"""
import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_MARKER = "_spec-template.json"
INSTANCE_MARKER = "_spec-instance.json"
NN_RE = re.compile(r"^\d\d_.*\.md$")

# case へコピーしない canonical 専有物（案件は参照実行）
NO_COPY = {
    "check_spec_doc.py", "gen_spec_case.py", "型ルールブック.md",
    TEMPLATE_MARKER, "_spec-check-config.schema.json",
}


def main():
    ap = argparse.ArgumentParser(description="型パッケージから案件インスタンスを起こす")
    ap.add_argument("case_dir", help="生成先の案件ディレクトリ（docs/設計書/<案件名>/ 等）")
    ap.add_argument("--from", dest="tpl_dir", default=HERE,
                    help="型ディレクトリ（既定 = このファイルの在処 canonical）")
    ap.add_argument("--force", action="store_true",
                    help="case-dir に NN_*.md が在っても上書きする")
    args = ap.parse_args()

    tpl_dir = os.path.abspath(args.tpl_dir)
    case_dir = os.path.abspath(args.case_dir)

    if not os.path.isdir(tpl_dir):
        print(f"⛔ 型ディレクトリが無い: {tpl_dir}", file=sys.stderr)
        return 2

    # fail-close: 型に stamp（身元）が無ければ生成しない
    if not os.path.isfile(os.path.join(tpl_dir, TEMPLATE_MARKER)):
        print(f"⛔ 型 {tpl_dir} に {TEMPLATE_MARKER} が無い（未 stamp の型からは生成しない）。"
              f"先に `python3 {os.path.join(tpl_dir, 'check_spec_doc.py')} {tpl_dir} --stamp`。",
              file=sys.stderr)
        return 2

    # fail-close: canonical（型）自身を上書きしない
    if os.path.realpath(case_dir) == os.path.realpath(tpl_dir):
        print(f"⛔ case-dir が型 dir と同一（型を上書きする＝汚染）。別 dir を指すこと。", file=sys.stderr)
        return 2

    # 型 marker から出自（version + manifest_hash）を読む
    try:
        tpl_marker = json.load(open(os.path.join(tpl_dir, TEMPLATE_MARKER), encoding="utf-8"))
    except Exception as e:
        print(f"⛔ 型 marker {TEMPLATE_MARKER} が読めない: {e}", file=sys.stderr)
        return 2

    os.makedirs(case_dir, exist_ok=True)

    # 既存 NN_*.md 誤上書きガード
    existing_nn = [n for n in os.listdir(case_dir) if NN_RE.match(n)]
    if existing_nn and not args.force:
        print(f"⛔ case-dir に既に NN_*.md が {len(existing_nn)} 件在る（誤上書き防止）。"
              f"別 dir か --force。", file=sys.stderr)
        return 2

    # NN_*.md と templates/ だけをコピー（canonical 専有物は除く）
    adopted = []
    for name in sorted(os.listdir(tpl_dir)):
        src = os.path.join(tpl_dir, name)
        if name in NO_COPY:
            continue
        if name.startswith("test_") and name.endswith(".py"):
            continue
        if name.startswith(".") or name == "__pycache__":
            continue
        if os.path.isdir(src):
            if name == "templates":
                dst = os.path.join(case_dir, name)
                if os.path.exists(dst):
                    shutil.rmtree(dst)
                shutil.copytree(src, dst)
            continue  # templates 以外の dir はコピーしない
        if NN_RE.match(name):
            shutil.copy2(src, os.path.join(case_dir, name))
            adopted.append(name[:2])  # NN 番号

    if not adopted:
        print(f"⛔ 型 {tpl_dir} に NN_*.md が無い（コピー対象ゼロ）。型が壊れている。", file=sys.stderr)
        return 2

    # _spec-instance.json（生成 manifest = 出自）
    instance = {
        "kind": "instance",
        "case": "〔案件名〕",  # 生成後に実案件名へ置換（案件モード --lock で 〔 が残れば BLOCK）
        "generated_from": {
            "template_version": tpl_marker.get("template_version"),
            "manifest_hash": tpl_marker.get("manifest_hash"),
        },
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "adopted_docs": adopted,
        "na_docs": {},  # 採用しない文書は {番号: "N/A 理由"} で後埋め
    }
    with open(os.path.join(case_dir, INSTANCE_MARKER), "w", encoding="utf-8") as fh:
        json.dump(instance, fh, ensure_ascii=False, indent=2)

    print(f"✅ 案件インスタンスを生成: {case_dir}")
    print(f"   - コピー: NN_*.md {len(adopted)} 件 + templates/（checker/ルールブック/型marker は非同梱＝canonical 参照）")
    print(f"   - 出自: 型 v{tpl_marker.get('template_version')}（{INSTANCE_MARKER} に凍結）")
    print(f"   次: 〔〕を全置換 + {INSTANCE_MARKER} の case 名を実案件名へ + 出自 manifest {'(_spec-input.json)'} を author")
    print(f"       → 途中の検査: python3 {os.path.join(tpl_dir, 'check_spec_doc.py')} {case_dir}")
    print(f"       → 封: skill spec-doc の seal.py に {case_dir} を渡す（check_spec_doc.py --lock を直に呼ばない）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
