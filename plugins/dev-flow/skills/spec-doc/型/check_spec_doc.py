#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_spec_doc.py — 設計書の型 universal fail-close ゲート（規律→機構の本丸）
==============================================================================
目的：「エージェントを替えても同じ設計書」を機械で担保する。型ルールブックの
      品質ゲート（Gate 0〜9）のうち機械化できるものを fail-close で強制する。
      チェックリスト（人が見る規律）を、非0終了する関門（機構）へ焼く。

■ 設計（2層に割る）:
   ┌ 型-universal checks（全案件共通・型が同梱＝本ファイル）
   │   U1 禁止語ゼロ            (Gate1/3)  … 測れない言葉が現行本文に無い
   │   U2 スナップショット語ゼロ (Gate9)    … 「未作成/作成中/並行改訂中…」が現行記述に無い
   │   U3 非正規状態語ゼロ      (Gate5)    … PROPOSED/PARTIAL/KNOWN-LIMIT を確からしさに使わない
   │   U5 Must トレーサビリティ空欄ゼロ (Gate2) … 17 表の Must 行に黙った空セルが無い
   │   U4 伝播未完ゼロ (--lock) (Gate8)    … CONFIRMED×ACTIVE で軸C未反映の Decision が残っていない
   │   U6 P0核の存在   (--lock) (Gate0)    … 00/01/15 が実在する
   │   U7 P0核の実質   (--lock)            … 見出しだけ/未記入プレースホルダ〔〕の空 P0 を落とす
   │   U8 出自 manifest (--lock)           … 設計書の出自（hearing 由来 or 直接発火）を宣言している
   │   U9 決定照合の記入 (--lock・警告だけ) … 15 §6 が在って空なら WARN（止めない）
   └ 案件-specific semantic checks（案件ごとに author＝per-case config）
       findings.dead 正規表現で「旧決定の言い換え残存」を炙り出す
       （案件が config で持つ）

■ fail-close（非0終了しないならゲートでない）:
   ① 対象0件（NN_*.md が無い）              → 非0終了(2)
   ② config が壊れている / schema 不整合      → 非0終了(2)
   ②b 対象文書が読めない（権限/文字コード/I-O）→ 非0終了(2)  ★握り潰さない（MAJ-06 根治）
   ②c 不明 key / --lock と --key 併用          → 非0終了(2)  ★部分実行での seal を封じる（MAJ-03 根治）
   ③ universal/semantic のヒットに証跡（台帳 ALLOW）が無い → BLOCK 非0終了(1)
   ④ 台帳に verdict=BLOCK（既知の真の違反・未修正）が残る  → BLOCK 非0終了(1)
   ④b 台帳エントリが不完全（reason/by/date 空・日付不正）  → BLOCK 非0終了(1)  ★証跡の強度担保（MAJ-04 根治）
   ⑤ U5 空セル / (--lock) U4 PROPAGATING / U6 P0核欠落 / U7 P0核が空
      / U8 出自 manifest 欠落・不整合 / supersedes 有で per-case config 無し → BLOCK 非0終了(1)
   ⑥ (--lock) 17 トレーサビリティ表が存在しない → BLOCK 非0終了(1)  ★外部レビューの指摘の根治
      （旧: 17 不在で U5 skip→PASS。rulebook は 17 を LOCK 条件と明記。存在まで＝中身完全性は MAJ-07）
   ⑥b (--lock) supersedes 有・findings 空 config に _about waiver 無し → BLOCK  ★MAJ-09 根治
      （旧: 空 config `{"findings":[]}` を置くだけで意味検査を silent 迂回）
   ⑥c (--lock) hearing manifest の requirements_ref が実在しない架空 path → BLOCK  ★MAJ-10 根治
      （旧: 非空 string ならファイル不在でも PASS。解決順=絶対/target 相対/案件の在る repo 相対）

■ 証跡台帳（cry-wolf 回避・自己申告を機械照合可能な証跡へ転換）:
   `_spec-check-台帳.json` = { "triaged": [
     { "check": "U1_禁止語" | "<findingキー>",
       "doc": "02_業務要件.md",
       "match": "<マッチ行に含まれる安定部分文字列>",
       "verdict": "ALLOW",          # ALLOW=誤検知/経緯/更新ログ/例示（残ってよい）
                                    # BLOCK =真の違反（修正するまで塞ぐ）
       "reason": "更新ログの是正記述。旧表現の引用＝残存でない",  # ★空不可
       "by": "<書いた人か窓>", "date": "2026-07-18" } ] }              # ★空不可・date=YYYY-MM-DD
   - 台帳に ALLOW 証跡がある候補のみ許容（gate 通過に寄与）。
   - reason/by/date のいずれかが空 or date が不正形式のエントリ＝証跡として無効＝BLOCK。
   - 1 証跡は 1 ヒットだけを許容する（同一 match を含む複数の違反行を1行で一括許容しない・MAJ-04）。
   - 台帳に記録が無い候補は「証跡欠落」＝BLOCK（人が classify し理由を残す）。
   - `match` は行内の安定部分文字列。行内容が変われば照合が外れて再浮上＝
     文書編集時の再仕分けを強制する（意図的な fail-close 特性）。

■ per-case config（案件ごとの意味検査・任意）:
   `_spec-check-config.json` = { "findings": [
     { "key": "F1_旧承認方式",
       "正解": "備品申請の承認は画面で行う(DEC-001)。『紙で承認』は DEAD",
       "dead": [ "紙.{0,10}(承認|押印)" ],
       "note": "更新ログの経緯記述は ALLOW／現行仕様として述べていれば BLOCK" } ] }
   config が有れば実行時に schema 検証する（必須キー/dead 非空/正規表現妥当性）。
   config が無い案件は universal checks だけ走る（semantic はスキップ・正直に告知）。
   ただし 15 台帳に supersedes（旧決定の差し替え）が在るのに config が無い＝旧意味残存を
   機械検査していない＝--lock で BLOCK（意味検査不要なら findings 空の config を _about で明示）。

■ 出自 manifest（--lock・MAJ-02）:
   `_spec-input.json` = { "provenance": "hearing" | "direct_fire",
     "hearing":     { "requirements_ref": "…/REQUIREMENTS.md", "version_or_hash": "…",
                      "req_map": { "REQ-01": ["02_…","15_…"] }, "unmigrated": 0 },
     "direct_fire": { "waived_by": "owner", "reason": "hearing 不要と owner 判定" } }
   設計書の出自（要件カード由来か・直接発火か）を宣言する。hearing 由来なら未移送0件を要求。

■ seal receipt（--lock PASS 時に出力・MAJ-07 部分 + MAJ-11 硬化）:
   `_spec-check-sealed.json` = 合格証跡（gate_version / sealed_at / 各文書の sha256
     / inputs_hash〔出自 manifest・config・台帳・checker〕）。
   将来の choke point 配線（合格証跡なしの handoff/LOCK を機械拒否）の evidence。
   ★ MAJ-11: receipt 書込失敗は --lock で BLOCK。
     「証跡なし seal」自体が穴＝書込失敗＝環境異常で seal を通さない（fail-close）。
     receipt は番号文書だけでなく inputs_hash（manifest/config/台帳/checker）も凍結する
     ＝seal 後に入力を差し替えても同じ doc hash で有効に見える穴を塞ぐ。
     ※案件モードでは case dir に checker が無い（canonical 参照実行）＝inputs_hash の
       checker 成分は null（manifest/config/台帳は実 hash）＝checker の改変は型の repo の PR とレビューが守る射程。

■ 型/案件の身元境界（MAJ-04・型-層と案件-層を混ぜない＝原則3を一段上に適用）:
   型パッケージ（この checker の在処）と案件インスタンス（各 repo の 設計書/）は
   同じ形のフォルダ＝在庫と案件の境界が機械的に無かった。身元を marker で内在化し fail-close:
     `_spec-template.json`（型の版+自己完全性ハッシュ）／`_spec-instance.json`（案件の生成 manifest=出自）
   モードは呼出側フラグでなく marker + canonical-path から自動判定（曖昧は BLOCK）:
     ・canonical 型 dir（checker の在処）        → 型モード（path 強制・marker 消しても迂回不能）
     ・_spec-template.json のみ                   → 型モード
     ・_spec-instance.json のみ                   → 案件モード（既存 U1-U8 + 出自照合）
     ・両方 marker                                 → BLOCK（型をコピーして変換せず埋めた"混ざり"＝攻撃②）
     ・両方無し                                     → 通常=案件モード+WARN / --lock=BLOCK（instance 宣言 or backfill せよ）
   型モードの歯（word check は走らせない＝型は禁止語を凡例で正当に踏むため）:
     ①各 NN_*.md にプレースホルダ 〔 が最低1つ（全消失＝案件として埋まった疑い＝攻撃①）
     ②自己完全性: 各ファイル sha256 を _spec-template.json.files と照合（版bump忘れ/非承認改変=BLOCK）
   案件モード --lock の追加: 出自照合（generated_from の version+manifest_hash を canonical 型と一致・
     不一致=古い型から生成=攻撃③）+ 生成 manifest 健全性（case 置換済・adopted 非空・na 理由非空）。
     ※出自照合は canonical 型に届く所でのみ＝seal 時に完結。下流は receipt を --verify-receipt で consume（B5）。

使い方:
   python3 check_spec_doc.py <設計書dir>          # 既定は . （設計書/ で実行）
   python3 check_spec_doc.py <設計書dir> --lock    # LOCK 前関門（U4/U6/U7/U8 + 出自照合も強制）
   python3 check_spec_doc.py <設計書dir> --key U1  # 特定 check/finding だけ（前方一致・--lock 併用不可）
   python3 check_spec_doc.py <型dir> --stamp       # 型モード専用: files/manifest_hash 再計算+版bump（承認編集後）
   python3 check_spec_doc.py <案件dir> --verify-receipt  # 合格証跡と現物 doc の一致検証（canonical 不要・下流 consume）
   python3 check_spec_doc.py <案件dir> --lock --against <型dir>  # 出自照合先を明示（既定=checker の在処）
   echo $?   # 0=pass / 1=BLOCK残 / 2=設定・引数・入力エラー / (型×--lock=誤用2)

■ 機械化しないゲート（正直に規律のまま残す・§4C）:
   Gate4 例外耐性 / Gate6 環境・運用 / Gate7 PoC進級 は文章判定が要る＝
   本 gate は判定しない。型ルールブックのチェックリスト（規律）で担保する。
   また 02 の BUS ごとの Given/When/Then 完全性・要件ID対応の意味整合は phrasing 変異で
   過検知しやすく機械化しない（U7 は「空/未記入」を落とすまで＝規律 checklist で深さを担保）。
"""
import re
import sys
import glob
import os
import json
import hashlib
import argparse
from datetime import datetime

GATE_VERSION = "1.6"  # 1.6=前提検証ゲート F2（15 §5 ASM の依存度×不確実性＋high×high の S2下流ブロック明示を --lock で機械照合）／1.5=状態を4直交軸へ（MAJ-01/02/03）

# ─────────────────────────────────────────────────────────────
# 型 universal 定数（全案件共通・型ルールブックと同期。増やす時は
# 型ルールブックの該当箇所も同時に直す＝二箇所同期の思想）
# ─────────────────────────────────────────────────────────────

# 禁止語（型ルールブック §禁止語リスト・測れない言葉）
禁止語 = [
    "一気通貫", "一本道", "迷わない", "シームレス", "直感的", "使いやすい",
    "分かりやすい", "高速", "サクサク", "柔軟", "最適", "しっかり", "きちんと",
    "スムーズ", "快適", "モダン", "リッチ", "ちゃんと", "いい感じ",
]

# スナップショット語（型ルールブック 原則12 / Gate9・並行作業の古い状態記述）
スナップショット語 = [
    "作成中", "未作成", "他ワーカー対応中", "本表作成時点", "並行改訂中", "未着手",
]

# 非正規状態語（型ルールブック 原則4・軸A〔証拠〕に使ってはいけない語＝正規語へ倒す）
非正規状態語 = ["PROPOSED", "PARTIAL", "KNOWN-LIMIT"]

# 状態を4つの直交軸で持つ（型ルールブック 原則4・MAJ-01）。各軸の値は他軸に依存しない
# ＝1軸6状態の混載（証拠×ライフサイクル×伝播）を解いて複合状態を表せるようにする。
# 軸D（文書 LOCKED）は文書単位ゆえ状態語彙でなく LOCK 述語（U4/U6/U7）が担う。
証拠状態 = ["CONFIRMED", "PROVISIONAL", "UNKNOWN"]                          # 軸A: 裏取りの度合い
ライフサイクル状態 = ["ACTIVE", "DEPRECATED", "SUPERSEDED"]                 # 軸B: 現行か退けたか（後2つは終端）
伝播状態 = ["未反映", "反映中", "PROPAGATING", "反映済", "確認済", "N/A"]     # 軸C: 全文書へ反映されたか（PROPAGATING=反映中の別名）
# 軸B の終端値（伝播完了を要さない＝CONFIRMED×DEPRECATED を誤 BLOCK しない核・B1）
ライフサイクル終端 = {"DEPRECATED", "SUPERSEDED"}
# U7 が「生きた状態軸あり」を判定する signal 語彙（旧 確からしさ状態 の後継・軸A証拠＋軸Bライフサイクル）
状態signal語 = 証拠状態 + ライフサイクル状態

# MoSCoW 優先度（U7 の 02 状態 signal 検知に使う）
MOSCOW = ["Must", "Should", "Could", "Won't", "Wont"]
# 17 トレーサビリティ表への掲載を要さない優先度（作らないと決めたもの＝鏡に映さなくてよい）
MOSCOW_OUT = {"Won't", "Wont"}

# 段階語彙（型ルールブック 原則5・PoC/MVP/本番を「別の完成条件」として分ける・段2 C3 で使う）
段階語 = ["PoC", "MVP", "本番"]

# 「そのセル/行は生きた指し先ではない」の宣言語（段2・型の作法『黙って空けず N/A: 理由』に対応）
退役マーカー = ["N/A", "削除", "欠番", "対象外", "未採用"]

# DEC 詳細子表の伝播必須6項目（原則7・15 の #### DEC-NNN 詳細 子表・machine-key 温存＝BLK-3）
DEC_REQUIRED_ITEMS = [
    "supersedes", "affected_documents", "migration_required",
    "propagation_status", "verified_by", "effective_from",
]
# CONFIRMED×ACTIVE DEC の LOCK を許す軸C値（反映済/確認済＋伝播不要の N/A・B2）
PROPAGATION_DONE = ["反映済", "確認済"]

# 前提（ASSUMPTION）採点の許容語彙（15 §5・型ルールブック Gate7 機械化拡張＝二箇所同期）
依存度不確実性語 = ["高", "中", "低"]
# high×high 前提が詳細子表『S2ブロック』に明示すべき下流着手ブロックの必須文言（前提検証ゲート F2）
HIGH_HIGH_BLOCK_MARKER = "S2 前提検証"

# P0 核（型ルールブック ロック判定・これが無ければ設計の土台が無い）
P0核 = {
    "00": "プロダクト宣言・読み方",
    "01": "憲法・絶対ルール",
    "15": "意思決定・未確定・リスク台帳",
}

LEDGER = "_spec-check-台帳.json"
CONFIG = "_spec-check-config.json"
INPUT_MANIFEST = "_spec-input.json"
RECEIPT = "_spec-check-sealed.json"

# 型/案件の身元 marker（MAJ-04・アーティファクト内在）
TEMPLATE_MARKER = "_spec-template.json"   # 型パッケージが同伴（版+自己完全性ハッシュ）
INSTANCE_MARKER = "_spec-instance.json"   # 案件インスタンスが同伴（生成 manifest=出自）

# --stamp / 自己完全性で hash する対象から除く（生成物・自己・テスト・ephemeral）
STAMP_EXCLUDE_NAMES = {TEMPLATE_MARKER, RECEIPT, LEDGER, ".DS_Store"}
STAMP_EXCLUDE_DIRS = {"__pycache__", ".pytest_cache", ".git"}

# 未記入プレースホルダの開き括弧（テンプレの 〔　〕）。authored 文書は置換済み＝残っていれば未記入。
PLACEHOLDER_CHAR = "〔"

# 改修影響整合カード（#6・改修 case のみ必須）— 02 の節/小節を見出しの signal 語で拾う。
# A=上流整合（触る層を CLAUDE.md まで遡り矛盾/supersede 宣言）／B=反転リスト（OK↔NG 反転の旧実例/旧ルール）。
CARD_SECTION_SIGNAL = "改修影響整合カード"
CARD_A_SIGNAL = "上流整合"
CARD_B_SIGNAL = "反転リスト"
CARD_C_SIGNAL = "歯の失効"   # C（#6 R4・改修 case）: この根治で不要になる/意味が変わる既存の歯を {畳む/据え置く/上書き}
# 小節 body の「N/A/なし＝未記入」判定。A/B は「なし/該当なし」も未記入、
# C（歯の失効）は「なし」明記を実記入に数える（honest-drift）。
_CARD_NA_LINE_RE = re.compile(r"^(n/?a|該当なし|なし|新規のため不要|[—–\-]+)\s*([（(].*[)）])?$", re.IGNORECASE)
_CARD_C_NA_LINE_RE = re.compile(r"^(n/?a|新規のため不要|[—–\-]+)\s*([（(].*[)）])?$", re.IGNORECASE)
_TABLE_SEP_RE = re.compile(r"^\|[\s:|-]+\|$")
_LIST_MARKER_RE = re.compile(r"^[-*+]\s*")

# date 形式（台帳の by/date 検証）
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# universal 語彙検査の定義（check_id, ラベル, 語リスト, 説明）
UNIVERSAL_WORD_CHECKS = [
    ("U1_禁止語", "Gate1/3 測れない言葉", 禁止語,
     "KPI か Given/When/Then に翻訳する。経緯/更新ログ/例示（❌…→✅…）は台帳で ALLOW"),
    ("U2_スナップショット語", "Gate9 鮮度", スナップショット語,
     "現行本文から過去時点の作業メモを除去し更新ログへ移す。DEPRECATED/経緯記述は台帳で ALLOW"),
    ("U3_非正規状態語", "Gate5 状態軸", 非正規状態語,
     "軸A〔証拠〕は正規語へ倒す（PROPOSED→PROVISIONAL/UNKNOWN 等）。用語定義/対照表は台帳で ALLOW"),
]

# --key で狙える既知 key（U4/U6/U7/U8 は --lock 専用＝--lock と --key は併用不可ゆえ含めない）
def known_targetable_keys(findings):
    return ([c for c, _, _, _ in UNIVERSAL_WORD_CHECKS]
            + ["U5"]
            + [f.get("key", "") for f in findings if f.get("key")])


def find_docs(target):
    """target ディレクトリの NN_*.md を昇順で返す。"""
    pat = os.path.join(target, "*.md")
    return sorted(
        [f for f in glob.glob(pat) if re.match(r"\d\d_", os.path.basename(f))]
    )


def read_all_docs(docs):
    """対象文書を一括で読み込む。 (doc_lines dict, unreadable [(path,err)]) を返す。
    ★ 読めない文書を握り潰さない（MAJ-06 根治）＝呼び出し側で unreadable 非空なら非0終了。"""
    doc_lines = {}
    unreadable = []
    for d in docs:
        try:
            with open(d, encoding="utf-8") as fh:
                doc_lines[d] = fh.read().splitlines()
        except Exception as e:
            unreadable.append((d, str(e)))
    return doc_lines, unreadable


def load_json_file(path, label):
    """JSON を読む。 (data|None, has_file, parse_error) を返す。"""
    if not os.path.exists(path):
        return None, False, False
    try:
        return json.load(open(path, encoding="utf-8")), True, False
    except Exception as e:
        print(f"  ⚠ {label} {path} の読み込みに失敗: {e}", file=sys.stderr)
        return None, True, True


def _file_sha256(path):
    """ファイルの sha256（不在/読めない=None）。receipt の inputs_hash 用（MAJ-11）。"""
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except Exception:
        return None


def _resolve_ref_exists(target, ref):
    """requirements_ref が指すファイルが実在するか（MAJ-10・架空 path 出自を弾く）。
    解決順: ①絶対 ②target dir 相対 ③案件の在る repo 相対（target から上へ .git まで。途中の CLAUDE.md の在る dir も起点に見る）。
    どれかで実ファイルに解決すれば True。"""
    if not (isinstance(ref, str) and ref.strip()):
        return False
    ref = ref.strip()
    # ① 絶対
    if os.path.isabs(ref) and os.path.isfile(ref):
        return True
    # ② target dir 相対
    if os.path.isfile(os.path.join(target, ref)):
        return True
    # ③ 案件の在る repo 相対（checker は plugin の中に居る＝checker の居所からは案件の repo に当たらない）
    d = os.path.abspath(target)
    while True:
        at_root = os.path.exists(os.path.join(d, ".git"))
        if at_root or os.path.exists(os.path.join(d, "CLAUDE.md")):
            if os.path.isfile(os.path.join(d, ref)):
                return True
        parent = os.path.dirname(d)
        if at_root or parent == d:
            return False
        d = parent


# ─────────────────────────────────────────────────────────────
# 証跡台帳の妥当性検証（MAJ-04：自己申告を機械照合可能な証跡へ）
# ─────────────────────────────────────────────────────────────

def validate_ledger(triaged):
    """台帳エントリを検証。 (valid, malformed[(entry,reason)]) を返す。
    reason/by/date が空 or date が YYYY-MM-DD でない or verdict 不正＝証跡として無効。"""
    valid, malformed = [], []
    for t in triaged:
        if not isinstance(t, dict):
            malformed.append((t, "エントリが object でない"))
            continue
        verdict = t.get("verdict")
        if verdict not in ("ALLOW", "BLOCK"):
            malformed.append((t, f"verdict『{verdict}』が ALLOW/BLOCK でない"))
            continue
        if not (t.get("check") and t.get("doc") and t.get("match")):
            malformed.append((t, "check/doc/match のいずれかが空"))
            continue
        bad = None
        for fld in ("reason", "by", "date"):
            v = t.get(fld)
            if not (isinstance(v, str) and v.strip()):
                bad = f"{fld} が空"
                break
        if bad is None and not _DATE_RE.match(str(t.get("date", "")).strip()):
            bad = f"date『{t.get('date')}』が YYYY-MM-DD 形式でない"
        if bad:
            malformed.append((t, bad))
            continue
        valid.append(t)
    return valid, malformed


def triage_for(triaged, check, doc, line, consumed):
    """(check, doc, line) に当たる "未消費" の台帳証跡を返す。無ければ None。
    ★ 1 証跡 1 ヒット（同一 match を含む複数行を1行で一括許容しない・MAJ-04）。"""
    base = os.path.basename(doc)
    for t in triaged:
        if id(t) in consumed:
            continue
        if t.get("check") == check and t.get("doc") == base:
            m = t.get("match", "")
            if m and m in line:
                return t
    return None


def scan_pattern(check, label, patterns, note, doc_lines, docs, triaged, consumed, is_regex):
    """
    1 検査（語 or 正規表現群）を全文書へ走らせる。
    戻り値 = (blocking件数, allow件数)。消費した証跡は consumed に id を積む。
    """
    print(f"\n{'='*70}\n■ {check}  [{label}]\n  注: {note}\n{'-'*70}")
    blocking = 0
    allow_ok = 0
    for doc in docs:
        lines = doc_lines[doc]
        for i, line in enumerate(lines, 1):
            hit = False
            for pat in patterns:
                if is_regex:
                    if re.search(pat, line):
                        hit = True
                        break
                else:
                    if pat in line:
                        hit = True
                        break
            if not hit:
                continue
            snippet = line.strip()[:110]
            base = os.path.basename(doc)
            t = triage_for(triaged, check, doc, line, consumed)
            if t is None:
                print(f"  ✗BLOCK 証跡欠落 [{base}:{i}] {snippet}")
                example = {"check": check, "doc": base, "match": line.strip()[:30],
                           "verdict": "ALLOW|BLOCK", "reason": "…", "by": "…", "date": "YYYY-MM-DD"}
                print("         → 台帳へ追記(例): " + json.dumps(example, ensure_ascii=False))
                blocking += 1
            elif t.get("verdict") == "ALLOW":
                consumed.add(id(t))
                allow_ok += 1
            else:  # verdict=BLOCK（既知の真の違反・未修正）
                consumed.add(id(t))
                print(f"  ✗BLOCK 既知違反未修正 [{base}:{i}] {snippet}  (台帳理由: {t.get('reason','')})")
                blocking += 1
    if blocking == 0:
        print(f"  ✅ pass（BLOCK 0・ALLOW 許容 {allow_ok} 件）")
    else:
        print(f"  ⛔ BLOCK {blocking} 件・ALLOW 許容 {allow_ok} 件")
    return blocking, allow_ok


# ─────────────────────────────────────────────────────────────
# 構造検査（台帳を使わず、そのものが違反＝常に BLOCK）
# ─────────────────────────────────────────────────────────────

def check_traceability_blanks(doc_lines, docs):
    """U5 Gate2：17 トレーサビリティ表の Must 行に黙った空セルが無いか。"""
    print(f"\n{'='*70}\n■ U5_トレーサビリティ空欄  [Gate2 追跡可能性]\n"
          f"  注: Must 行の空セルは禁止。該当なしは『N/A: 理由』を書く（黙って空けない）\n{'-'*70}")
    trace_docs = [d for d in docs
                  if re.match(r"17_", os.path.basename(d))
                  or "トレーサビリティ" in os.path.basename(d)]
    if not trace_docs:
        print("  – 17 トレーサビリティ表が未作成 → U5 スキップ（P0 段では可・実装正本ロック前に作る）")
        return 0
    blocking = 0
    for doc in trace_docs:
        base = os.path.basename(doc)
        for i, line in enumerate(doc_lines[doc], 1):
            s = line.strip()
            # markdown テーブル行（| で始まり | で終わる）かつ Must を含む行
            if not (s.startswith("|") and s.endswith("|")):
                continue
            if "Must" not in s:
                continue
            # 区切り行（|---|---|）は除外
            if re.match(r"^\|[\s:|-]+\|$", s):
                continue
            cells = [c.strip() for c in s.strip("|").split("|")]
            empty = [j for j, c in enumerate(cells) if c == ""]
            if empty:
                print(f"  ✗BLOCK Must行に空セル {len(empty)}個 [{base}:{i}] {s[:90]}")
                blocking += 1
    if blocking == 0:
        print("  ✅ pass（Must 行の空セル 0）")
    else:
        print(f"  ⛔ BLOCK {blocking} 行（Must 行に空セル。N/A: 理由 で埋めるか値を入れる）")
    return blocking


def _traceability_docs(docs):
    """17_ で始まる or basename に「トレーサビリティ」を含む文書。"""
    return [d for d in docs
            if re.match(r"17_", os.path.basename(d))
            or "トレーサビリティ" in os.path.basename(d)]


def check_traceability_exists(docs):
    """U6b Gate2（--lock・MAJ-06 根治）：17 トレーサビリティ表が最低1つ存在するか。
    旧穴: 17 不在で check_traceability_blanks が silent skip→PASS＝対応表ゼロで LOCK 可能。
    型ルールブックは 17 を LOCK 条件に挙げている。※存在まで（中身完全性=各 Must BUS の照合は MAJ-07）。"""
    print(f"\n{'='*70}\n■ U6b_トレーサビリティ表の存在  [Gate2・--lock]\n"
          f"  注: LOCK は 17 対応表を要求（要件↔テストの追跡）。※中身の完全照合は MAJ-07（Round2）\n{'-'*70}")
    if _traceability_docs(docs):
        print("  ✅ pass（17 トレーサビリティ表が実在）")
        return 0
    print("  ✗BLOCK 17 トレーサビリティ表が無い＝要件とテストの追跡がゼロで LOCK 不可"
          "（17_要件トレーサビリティ表.md を作る。空/見出しだけの 17 は塞げない=MAJ-07 の担当）")
    return 1


def _table_data_cells(line):
    """markdown テーブルの data 行なら cell list を返す（見出し区切り/非テーブルは None）。"""
    s = line.strip()
    if not (s.startswith("|") and s.endswith("|")):
        return None
    if re.match(r"^\|[\s:|-]+\|$", s):  # |---|---| 区切り行
        return None
    return [c.strip() for c in s.strip("|").split("|")]


def _bus_inventory(doc_lines, docs):
    """02 の BUS インベントリ表から {BUS-ID: 優先度語 or None} を返す（＋02 doc path）。
    data 行 = col0 が ^BUS-\\d+$。優先度 = 行 cell に含まれる MoSCoW 語（位置非依存で robust）。"""
    d02 = _doc_by_prefix(doc_lines, docs, "02")
    bus = {}
    if d02 is None:
        return bus, d02
    for line in doc_lines[d02]:
        cells = _table_data_cells(line)
        if not cells:
            continue
        if not re.match(r"^BUS-\d+$", cells[0]):
            continue
        prio = next((mo for mo in MOSCOW if any(mo in c for c in cells)), None)
        bus[cells[0]] = prio
    return bus, d02


def _ac_definitions(doc_lines, d02):
    """02 の AC 定義を抽出（MAJ-12 と段2 で共有＝2 箇所 parse の drift を作らない）。
    定義 = **AC-NN** 太字 ∧ 同一行に 対\\s*BUS-NN（凡例/散文の裸 AC-NN は太字＋対 が揃わず除外）。
    戻り: (ac_counts{AC-ID:出現回数}, ac_of_bus{BUS-ID:set(AC-ID)}, ac_line_no{AC-ID:行番号1始まり})"""
    ac_counts, ac_of_bus, ac_line_no = {}, {}, {}
    if d02 is None:
        return ac_counts, ac_of_bus, ac_line_no
    for i, raw in enumerate(doc_lines[d02], 1):
        line = _live(raw)   # ~~AC-07~~（退役の記録）は現行の AC 集合に入れない
        bm = re.search(r"対\s*(BUS-\d+)", line)   # str 正規表現＝\s が全角空白 U+3000 も拾う
        if not bm:
            continue
        for m in re.finditer(r"\*\*(AC-\d+)\*\*", line):
            ac_id = m.group(1)
            ac_counts[ac_id] = ac_counts.get(ac_id, 0) + 1
            ac_of_bus.setdefault(bm.group(1), set()).add(ac_id)
            ac_line_no.setdefault(ac_id, i)
    return ac_counts, ac_of_bus, ac_line_no


def check_ac_coverage(doc_lines, docs):
    """MAJ-12（--lock・新設）: 02 全 BUS に ≥1 AC ＋ AC 全体一意 ＋ 13 の対応 AC ⊆ 02 の AC 集合。
    穴（Codex :384）: U7 の『実質』は例文/凡例1語で通り、全 BUS が最小 AC 無しでも 13 が架空 AC を
    指しても PASS だった。要件(BUS)と合格条件(AC)の紐付けを機械照合する。"""
    print(f"\n{'='*70}\n■ AC_カバレッジ  [MAJ-12 要件↔合格条件・--lock]\n"
          f"  注: 全 BUS に最小AC(対 BUS-NN) ≥1 / AC-NN は文書内全体一意 / 13 の対応AC は 02 に実在\n{'-'*70}")
    bus, d02 = _bus_inventory(doc_lines, docs)
    if d02 is None:
        print("  – 02 が無い → skip（存在は U6 が担当）")
        return 0
    blocking = 0
    ac_counts, ac_of_bus, ac_line_no = _ac_definitions(doc_lines, d02)
    ac_set = set(ac_counts)
    # (b) AC-NN は文書内全体一意
    for ac_id in sorted(ac_counts):
        if ac_counts[ac_id] > 1:
            print(f"  ✗BLOCK AC-ID 重複 {ac_id}（{ac_counts[ac_id]}回）＝文書内全体一意でない")
            blocking += 1
    # (a) 各 BUS に対応 AC ≥1（Won't/Out は BUS 表に置かない＝02 スケルトンの導線で解く）
    for bid in sorted(bus):
        if not ac_of_bus.get(bid):
            print(f"  ✗BLOCK {bid} に最小AC（対 {bid}）が無い＝要件と合格条件が離れている"
                  f"（Won't/作らない は BUS 表でなく 02 §5 Out に置く）")
            blocking += 1
    # (13 側) 各 TEST の 対応：… 行の AC-NN が 02 の AC 集合に実在（孤児参照を塞ぐ）
    d13 = _doc_by_prefix(doc_lines, docs, "13")
    if d13 is not None:
        base13 = os.path.basename(d13)
        for i, line in enumerate(doc_lines[d13], 1):
            if "対応" not in line:
                continue
            for m in re.finditer(r"AC-\d+", line):
                if m.group(0) not in ac_set:
                    print(f"  ✗BLOCK 13 の対応 {m.group(0)} が 02 の AC 集合に無い（孤児参照）[{base13}:{i}]")
                    blocking += 1
    if blocking == 0:
        print(f"  ✅ pass（BUS {len(bus)}件 全て AC 紐付け・AC {len(ac_set)}件 一意・13 の対応 AC 実在）")
    else:
        print(f"  ⛔ BLOCK {blocking} 件（BUS↔AC の紐付け/一意/実在を直す）")
    return blocking


# ─────────────────────────────────────────────────────────────
# 段2「中身」の検査 — 空集合ゆえに真になる照合（vacuous truth）を潰す
#
# 段1 は見張りが *どこを* 見るかを直した。だが既存の照合は例外なく「A の各要素が B に
# 実在するか」の片方向で、**A を空にすれば照合対象がゼロ件＝自動的に真**だった。
# 実測（実案件 19 文書に中身抜き変異 10 種）: 9/10 が --lock を PASS。
#   例) 13 受入を空洞化 / 13 の GWT 全削除 / 13 の TEST を 17本→1本に間引き /
#       13 の「対応：AC-NN」行を全削除 / 12・16・18 を空洞化 / 02 の AC の GWT 全削除 /
#       17 の Should 要件セクション削除 —— いずれも緑。
# 段2 は 2 本の芯で塞ぐ:
#   ① 採用宣言と実体の一致（adopted と書いたなら中身がある／無いなら na に理由）
#   ② 参照の双方向化（02 の AC は 13 で消費される・17 が指す TEST は 13 に実在する
#      ・13 が名乗る段階は 12 に定義されている）
# ★設計原則: 「A ⊆ B」型の歯を足す時は必ず「A が空でないこと」を同時に要求する。
#   さもないと『消せば通る』が残る（段1 の allowlist と同型の穴）。
# ─────────────────────────────────────────────────────────────

def _live(s):
    """取り消し線 ~~…~~ で囲まれた部分を落とした「現行として生きている」テキスト。
    実案件の慣行: 退役した AC/TEST は番号を振り直さず ~~AC-07~~ / ~~TEST-09~~ と打ち消して
    削除理由を残す（後方の参照を壊さないため）。これを現行の宣言と読むと誤検知になる。"""
    return re.sub(r"~~.*?~~", "", s)


def _body_lines(doc_lines, doc):
    """中身の行＝見出し/メタ/凡例 blockquote/表区切り を除いた実質行（_is_boilerplate の逆）。"""
    return [ln for ln in doc_lines[doc] if not _is_boilerplate(ln)]


def _adopted_numbers(target):
    """_spec-instance.json の adopted_docs（採用すると宣言した文書番号）。読めなければ None。"""
    inst, has, err = load_json_file(os.path.join(target, INSTANCE_MARKER), "生成 manifest")
    if not has or err or not isinstance(inst.get("adopted_docs"), list):
        return None
    return [str(x).strip() for x in inst["adopted_docs"] if str(x).strip()]


def check_adopted_substance(target, doc_lines, docs):
    """S2-C1（--lock・段2）: 採用宣言した文書が実在し、かつ中身を持つか。
    旧穴: U6 の存在検査も U7 の実質検査も射程は P0核（00/01/15）だけ＝12/13/16/18 は
    丸ごと空洞でも、削除しても（15 台帳が偶然名指ししない限り）PASS だった。
    「adopted と書いたなら中身がある／持てないなら na_docs に理由付きで落とす」を機械化する。"""
    print(f"\n{'='*70}\n■ S2-C1_採用宣言の実体  [段2 中身・--lock]\n"
          f"  注: adopted_docs に載せた文書は実在し中身を持つこと（空章のまま LOCK させない）\n{'-'*70}")
    adopted = _adopted_numbers(target)
    if adopted is None:
        print("  – 生成 manifest の adopted_docs が読めない → skip（宣言そのものは 生成manifest健全性 が担当）")
        return 0
    blocking = 0
    for num in sorted(set(adopted)):
        d = _doc_by_prefix(doc_lines, docs, num)
        if d is None:
            print(f"  ✗BLOCK {num}_ を採用宣言（adopted_docs）しているのに文書が無い"
                  f"（作るか、na_docs に {{\"{num}\":\"N/A 理由\"}} で理由付きで落とす）")
            blocking += 1
            continue
        body = _body_lines(doc_lines, d)
        if not body:
            print(f"  ✗BLOCK {os.path.basename(d)} が空洞（見出し/メタ/凡例だけで中身の行が 0）"
                  f"＝採用宣言と実体が食い違う")
            blocking += 1
    if blocking == 0:
        print(f"  ✅ pass（採用宣言 {len(set(adopted))} 文書すべて実在かつ中身あり）")
    else:
        print(f"  ⛔ BLOCK {blocking} 件（中身を書くか na_docs に理由付きで落とす）")
    return blocking


def _test_sections(doc_lines, docs):
    """13 の TEST 節を返す: (d13, order[TEST-ID...重複込み], sections{TEST-ID: (行番号, [節の行])})。
    節 = `## 〜 #### TEST-NN` 見出しから、次の同格以上の見出しまで。"""
    d13 = _doc_by_prefix(doc_lines, docs, "13")
    order, sections = [], {}
    if d13 is None:
        return d13, order, sections
    cur, buf, start = None, [], 0
    for i, raw in enumerate(doc_lines[d13], 1):
        line = _live(raw)   # ~~TEST-09~~（退役の記録）は現行の TEST 集合に入れない
        # 枝番を丸めない（TEST-07 と TEST-07a は別テスト＝丸めると偽の重複になる）
        m = re.match(r"^#{2,4}\s*(TEST-\d+[A-Za-z]*)", line.strip())
        if m:
            if cur:
                sections.setdefault(cur, (start, buf))
            cur, buf, start = m.group(1), [], i
            order.append(cur)
            continue
        if cur and re.match(r"^#{1,4}\s", line.strip()):
            sections.setdefault(cur, (start, buf))
            cur, buf = None, []
            continue
        if cur:
            buf.append(line)
    if cur:
        sections.setdefault(cur, (start, buf))
    return d13, order, sections


def check_acceptance_substance(doc_lines, docs):
    """S2-C2/C4（--lock・段2）: 受入（13）の実体と、02↔13↔17 の参照双方向化。
    (a) 13 が在るなら TEST 節 ≥1（空洞・TEST 全消しを落とす）
    (b) TEST-ID は 13 内で一意
    (c) 各 TEST 節に Given/When/Then が揃う（合格条件の実体＝GWT を抜いた 13 を落とす）
    (d) 各 TEST 節に「対応：… AC-NN」がある（要件との紐付けを抜いた 13 を落とす）
    (e) ★逆向き: 02 の各 AC が 13 のどれかの TEST に消費されている（13 を間引く/空にする攻撃の芯）
    (f) 17 が指す TEST-ID が 13 に実在（架空テストで表を埋める攻撃）"""
    print(f"\n{'='*70}\n■ S2-C2/C4_受入の実体と双方向  [段2 中身・--lock]\n"
          f"  注: 13 の TEST に GWT と対応AC がある / 02 の全 AC が 13 で消費 / 17 の TEST が 13 に実在\n{'-'*70}")
    d13, order, sections = _test_sections(doc_lines, docs)
    if d13 is None:
        print("  – 13 が無い → skip（採用宣言との整合は S2-C1 が担当）")
        return 0
    base13 = os.path.basename(d13)
    blocking = 0
    # (a) TEST 節 ≥1
    if not order:
        print(f"  ✗BLOCK 13 に TEST 節が 0（`### TEST-NN` が無い）＝受入条件ゼロで LOCK 不可 [{base13}]")
        blocking += 1
    # (b) 一意
    for t in sorted(set(order)):
        if order.count(t) > 1:
            print(f"  ✗BLOCK 13 に同 {t} が {order.count(t)}回＝TEST-ID が一意でない")
            blocking += 1
    # (c)(d) 各 TEST の実体
    consumed_ac = set()
    for t in sorted(sections):
        ln, buf = sections[t]
        text = "\n".join(buf)
        missing = [w for w in ("Given", "When", "Then") if w not in text]
        if missing:
            print(f"  ✗BLOCK {t} に Given/When/Then が無い（欠: {'/'.join(missing)}）"
                  f"＝合格条件が測れる形で書かれていない [{base13}:{ln}]")
            blocking += 1
        # 紐付け先は AC だけではない（DEC 専用の回帰テスト等が正当に在る＝実案件で確認）。
        # 要求するのは「対応先の ID が 1 つ以上ある」こと。AC の網羅は下の (e) が逆向きで担保する。
        acs, linked = set(), set()
        for raw in buf:
            line = _live(raw)
            if "対応" in line:
                acs |= {m.group(0) for m in re.finditer(r"AC-\d+", line)}
                linked |= {m.group(0) for m in
                           re.finditer(r"(?:AC|BUS|DEC|RULE|PRINCIPLE|NFR)-[\w\d]+", line)}
        if not linked:
            print(f"  ✗BLOCK {t} に『対応：…』の紐付け先 ID が無い＝何を検査するテストか辿れない"
                  f" [{base13}:{ln}]")
            blocking += 1
        consumed_ac |= acs
    # (e) 逆向き: 02 の全 AC が 13 で消費されているか
    _bus, d02 = _bus_inventory(doc_lines, docs)
    ac_counts, _of_bus, ac_line_no = _ac_definitions(doc_lines, d02)
    for ac in sorted(ac_counts):
        if ac not in consumed_ac:
            print(f"  ✗BLOCK 02 の {ac} を検査する TEST が 13 に無い（合格条件が書かれていない要件）"
                  f" [{os.path.basename(d02)}:{ac_line_no.get(ac, 0)}]")
            blocking += 1
    # (f) 17 が指す TEST-ID が 13 に実在
    defined = set(order)
    for doc in _traceability_docs(docs):
        b = os.path.basename(doc)
        for i, raw in enumerate(doc_lines[doc], 1):
            cells = _table_data_cells(raw)
            if cells is None:
                continue
            for cell in cells:
                # 退役の記録は「生きた指し先」ではない: ~~TEST-09~~ の打ち消しに加えて、
                # セル自体が N/A・削除・欠番・対象外・未採用 を宣言していれば追跡対象から外す
                # （型の作法「黙って空けず N/A: 理由 を書く」に合わせた解釈。実案件で確認）。
                if any(k in cell for k in 退役マーカー):
                    continue
                for m in re.finditer(r"TEST-\d+[A-Za-z]*", _live(cell)):
                    if m.group(0) not in defined:
                        print(f"  ✗BLOCK 17 が指す {m.group(0)} が 13 に実在しない（架空テスト）[{b}:{i}]")
                        blocking += 1
    if blocking == 0:
        print(f"  ✅ pass（TEST {len(defined)}件 全て GWT+対応AC あり・02 の AC {len(ac_counts)}件 全て 13 で消費・17 の TEST 実在）")
    else:
        print(f"  ⛔ BLOCK {blocking} 件（受入の中身を書く。要件を落としたなら 02 側の AC も消す）")
    return blocking


def check_ac_substance(doc_lines, docs):
    """S2-C4b（--lock・段2）: 02 の各 AC 定義が Given/When/Then の実体を持つか。
    旧穴: MAJ-12 は AC-ID の紐付け・一意・実在しか見ない＝AC 定義行だけ残して GWT を
    全削除しても PASS（実測）。AC は「測れる合格条件」であって ID の羅列ではない。"""
    print(f"\n{'='*70}\n■ S2-C4b_ACの実体  [段2 中身・--lock]\n"
          f"  注: 02 の各 AC-NN 定義に Given/When/Then が揃っていること（ID だけの AC を落とす）\n{'-'*70}")
    _bus, d02 = _bus_inventory(doc_lines, docs)
    if d02 is None:
        print("  – 02 が無い → skip（存在は U6 が担当）")
        return 0
    lines = doc_lines[d02]
    ac_counts, _of_bus, ac_line_no = _ac_definitions(doc_lines, d02)
    if not ac_counts:
        print("  – 02 に AC 定義が 0 → skip（BUS↔AC の紐付けは AC_カバレッジ が担当）")
        return 0
    starts = sorted(ac_line_no.values())
    blocking = 0
    for ac in sorted(ac_counts, key=lambda a: ac_line_no.get(a, 0)):
        s = ac_line_no[ac]
        nxt = next((x for x in starts if x > s), len(lines) + 1)
        # 次の AC 定義 or 次の見出し までを、その AC のブロックとする
        end = nxt
        for j in range(s + 1, nxt):
            if lines[j - 1].strip().startswith("#"):
                end = j
                break
        block_text = "\n".join(lines[s - 1:end - 1])
        missing = [w for w in ("Given", "When", "Then") if w not in block_text]
        if missing:
            print(f"  ✗BLOCK {ac} に Given/When/Then が無い（欠: {'/'.join(missing)}）"
                  f"＝ID だけで合格条件の中身が無い [{os.path.basename(d02)}:{s}]")
            blocking += 1
    if blocking == 0:
        print(f"  ✅ pass（AC {len(ac_counts)}件 すべて GWT の実体あり）")
    else:
        print(f"  ⛔ BLOCK {blocking} 件（AC に Given/When/Then を書く）")
    return blocking


def check_stage_definition(doc_lines, docs):
    """S2-C3（--lock・段2）: 段階（12）の実体と、13 の段階注記との双方向。
    (a) 12 が在るなら本文に段階語（PoC/MVP/本番）が ≥1（空洞化した 12 を落とす）
    (b) 13 の各 TEST が名乗る段階が 12 に定義済み（12 を空にすると全部ここで孤児になる）"""
    print(f"\n{'='*70}\n■ S2-C3_段階の実体  [段2 中身・--lock]\n"
          f"  注: 12 が段階を定義している / 13 の『段階：X』の X が 12 に実在する\n{'-'*70}")
    d12 = _doc_by_prefix(doc_lines, docs, "12")
    blocking = 0
    defined = set()
    if d12 is not None:
        body12 = "\n".join(_body_lines(doc_lines, d12))
        defined = {s for s in 段階語 if s in body12}
        if not defined:
            print(f"  ✗BLOCK {os.path.basename(d12)} の本文に段階語（{'/'.join(段階語)}）が 0"
                  f"＝段階が定義されていない（見出しだけの空洞）")
            blocking += 1
    _d13, _order, sections = _test_sections(doc_lines, docs)
    used = {}
    for t, (ln, buf) in sections.items():
        for line in buf:
            m = re.search(r"段階\s*[：:]\s*(.+)$", line)
            if not m:
                continue
            for s in 段階語:
                if s in m.group(1):
                    used.setdefault(s, (t, ln))
    if d12 is not None:
        for s in sorted(used):
            if s not in defined:
                t, ln = used[s]
                print(f"  ✗BLOCK 13 の {t} が名乗る段階『{s}』が 12 に定義されていない（孤児段階）")
                blocking += 1
    if blocking == 0:
        print(f"  ✅ pass（12 の段階 {sorted(defined) or '（12 無し=skip）'}・13 が使う段階 {sorted(used)} は定義済み）")
    else:
        print(f"  ⛔ BLOCK {blocking} 件（12 に段階定義を書く／13 の段階名を 12 に合わせる）")
    return blocking


def check_premise_verification(doc_lines, docs):
    """前提検証ゲート F2（--lock・新設）: 15 §5 前提(ASM)に依存度×不確実性の採点があり、
    high×high(依存度=高 ∧ 不確実性=高) の前提は詳細子表『S2ブロック』に
    『S2 前提検証を通すまで下流着手ブロック』の明示があることを機械照合する。
    ＝最も損失の大きい未証明前提を、下流投資(実装)の前に S2 で潰す関門(F2)。
    機械化するのは構造(採点が高/中/低で入っている・high×high にブロック明示がある)のみ＝
    『どれが high×high か』の判断は人に残す(型ルールブック Gate7 の文章判定境界を壊さない)。
    索引 data 行(col0=^ASM-\\d+$)→ col2=依存度 / col3=不確実性 を位置固定で読む(RISK と同型)。
    #### ASM-NNN 詳細 配下の | S2ブロック… | 記入 | 行を子表 scope で拾う(DEC 子表と同型)。"""
    print(f"\n{'='*70}\n■ 前提検証ゲート  [F2 未証明前提↔S2ブロック・--lock]\n"
          f"  注: 15 §5 の ASM に依存度×不確実性 採点 / high×high は『S2 前提検証まで下流着手ブロック』明示必須\n{'-'*70}")
    d15 = _doc_by_prefix(doc_lines, docs, "15")
    if d15 is None:
        print("  – 15 が無い → skip（存在は U6 が担当）")
        return 0
    scores = {}    # ASM-ID → {"依存度","不確実性"}（正規語 or None）
    s2block = {}   # ASM-ID → 詳細子表『S2ブロック』行の記入値
    cur = None     # 現在の ASM 詳細子表の対象 ASM-ID
    for line in doc_lines[d15]:
        s = line.strip()
        hm = re.match(r"^####\s+.*?(ASM-\d+)", s)   # #### ASM-NNN 詳細 で子表対象を切替
        if hm:
            cur = hm.group(1)
            s2block.setdefault(cur, None)
            continue
        if s.startswith("## ") or s.startswith("---") or s.startswith("### "):
            cur = None   # セクション/水平線で子表 scope を閉じる
        cells = _table_data_cells(line)
        if not cells:
            continue
        if re.match(r"^ASM-\d+$", cells[0]):
            def _pick(idx):
                return cells[idx] if len(cells) > idx and cells[idx] in 依存度不確実性語 else None
            scores[cells[0]] = {"依存度": _pick(2), "不確実性": _pick(3)}
        elif cur is not None and len(cells) >= 2 and cells[0].startswith("S2ブロック"):
            s2block[cur] = cells[1]
    blocking = 0
    # (a) 採点行が最低1（前提を1つも採点していない設計は F2 を通していない）
    if not scores:
        print("  ✗BLOCK 15 §5 前提(ASM)テーブルに採点行が0＝未証明前提を採点していない"
              "（最低1行を依存度×不確実性で採点せよ。前提ゼロと言い切れる設計は無い）")
        return 1
    for asm in sorted(scores):
        dep, unc = scores[asm]["依存度"], scores[asm]["不確実性"]
        # (b) 採点が高/中/低で位置固定に読めること
        if dep is None or unc is None:
            print(f"  ✗BLOCK {asm} の依存度/不確実性が 高/中/低 で位置固定に読めない（col2=依存度・col3=不確実性）")
            blocking += 1
            continue
        # (c) high×high は S2 下流着手ブロックの明示必須（N/A で逃がさない）
        if dep == "高" and unc == "高":
            v = s2block.get(asm)
            ok = (isinstance(v, str) and HIGH_HIGH_BLOCK_MARKER in v
                  and "N/A" not in v and "N-A" not in v)
            if not ok:
                print(f"  ✗BLOCK {asm} は high×high(依存度高×不確実性高) だが 詳細子表『S2ブロック』に"
                      f"『{HIGH_HIGH_BLOCK_MARKER}を通すまで下流着手ブロック』の明示が無い"
                      f"（最も損失の大きい賭け＝作り込む前に S2 で潰す関門を明示せよ）")
                blocking += 1
    if blocking == 0:
        print(f"  ✅ pass（ASM {len(scores)}件 採点済・high×high は S2 下流ブロック明示）")
    else:
        print(f"  ⛔ BLOCK {blocking} 件（前提の採点／high×high の S2 ブロック明示を直す）")
    return blocking


def check_traceability_coverage(doc_lines, docs):
    """MAJ-07（--lock・新設）: 02 の Must BUS ⊆ 17 の要件列 ＋ 偽装17検知 ＋ BUS一意 ＋ 孤児。
    穴（Codex :306）: U5 は行に Must 文字と空セルがあるかだけ＝Must 行を丸ごと落としても PASS。
    17 の col0（要件列）を BUS 集合として parse し、02 の Must と集合照合する。"""
    print(f"\n{'='*70}\n■ 17_トレーサビリティ照合  [MAJ-07 Must↔17・--lock]\n"
          f"  注: 偽装17(BUS 0行)検知 / 02 の Must BUS 全カバー / 17 の BUS 一意 / 孤児 BUS 検知\n{'-'*70}")
    trace_docs = _traceability_docs(docs)
    if not trace_docs:
        print("  – 17 が無い → skip（存在ゲートは U6b が担当）")
        return 0
    bus, _d02 = _bus_inventory(doc_lines, docs)
    must_bus = {b for b, p in bus.items() if p == "Must"}
    bus_set = set(bus)
    seen17 = []   # 17 の col0（要件列）に現れる BUS-ID（順序保持・重複込み）
    for doc in trace_docs:
        for line in doc_lines[doc]:
            cells = _table_data_cells(line)
            if not cells:
                continue
            m = re.match(r"^(BUS-\d+)$", cells[0])
            if m:
                seen17.append(m.group(1))
    blocking = 0
    # (a) 偽装17: BUS data 行 0（見出し/区切りだけの空表）
    if not seen17:
        print("  ✗BLOCK 17 に BUS data 行が0＝見出し/区切りだけの偽装トレーサビリティ表")
        blocking += 1
    set17 = set(seen17)
    # (c) 17 内 BUS 一意
    for b in sorted(set17):
        if seen17.count(b) > 1:
            print(f"  ✗BLOCK 17 に同 {b} が {seen17.count(b)}回＝一意でない")
            blocking += 1
    # (b) Must カバレッジ: 02 の各 Must BUS が 17 に実在
    for b in sorted(must_bus):
        if b not in set17:
            print(f"  ✗BLOCK Must要件 {b} が 17 トレーサビリティ表に無い（追跡ゼロ・Must 行脱落）")
            blocking += 1
    # (d) 孤児 BUS: 17 にあって 02 に無い
    for b in sorted(set17):
        if b not in bus_set:
            print(f"  ✗BLOCK 17 の {b} が 02 の BUS 集合に無い（架空 BUS で埋めた）")
            blocking += 1
    # (e) 段2: Must 以外（Should/Could/優先度未記入）も鏡に映す。Won't だけが免除。
    #     旧穴: Must だけを見ていたので 17 から Should 要件の節を丸ごと消しても PASS だった（実測）。
    for b in sorted(bus_set - must_bus - set17):
        prio = bus.get(b) or "優先度未記入"
        if prio in MOSCOW_OUT:
            continue
        print(f"  ✗BLOCK {b}（{prio}）が 17 トレーサビリティ表に無い"
              f"＝作ると決めた要件が鏡に映っていない（Won't なら 02 §5 Out へ move）")
        blocking += 1
    if blocking == 0:
        print(f"  ✅ pass（17 BUS {len(set17)}件・Must {len(must_bus)}件 全カバー・孤児/重複0）")
    else:
        print(f"  ⛔ BLOCK {blocking} 件（Must カバレッジ/偽装/一意/孤児を直す）")
    return blocking


def _dec_index_and_details(doc_lines, docs):
    """15 から DEC 索引の軸別状態 {DEC-ID: {"証拠","ライフサイクル","伝播"}} と
    DEC 詳細子表 {DEC-ID: {項目: 記入値}} を返す（MAJ-01・軸別多列を位置固定で読む）。
    索引表 data 行（col0=^DEC-\\d+$）→ col2=証拠(軸A) / col3=ライフサイクル(軸B) / col4=伝播(軸C)。
    first-match 廃止（BLK-1: 単一列＋first-match だと複合状態 CONFIRMED×DEPRECATED から CONFIRMED を
    拾い伝播ゲートで誤 BLOCK する）＝各軸を位置固定で読み、正規語のみ採用（不正/欠落は None）。
    #### DEC-NNN 詳細 見出し配下の | 項目 | 記入 | 子表 → 6項目 dict（項目 cell の英語 prefix で同定・BLK-3 machine-key 温存）。"""
    d15 = _doc_by_prefix(doc_lines, docs, "15")
    axes, details = {}, {}
    if d15 is None:
        return axes, details, d15
    cur = None   # 現在の DEC 詳細子表の対象 DEC-ID
    for line in doc_lines[d15]:
        s = line.strip()
        hm = re.match(r"^####\s+.*?(DEC-\d+)", s)   # #### DEC-NNN 詳細 … で子表対象を切替
        if hm:
            cur = hm.group(1)
            details.setdefault(cur, {})
            continue
        if s.startswith("## ") or s.startswith("---") or s.startswith("### "):
            cur = None   # セクション/水平線で子表 scope を閉じる（別 DEC の混線防止）
        cells = _table_data_cells(line)
        if not cells:
            continue
        if re.match(r"^DEC-\d+$", cells[0]):
            # 索引 data 行: 軸A=col2 / 軸B=col3 / 軸C=col4 を位置固定で読む（正規語のみ・不正/欠落は None）
            def _pick(idx, vocab):
                return cells[idx] if len(cells) > idx and cells[idx] in vocab else None
            axes[cells[0]] = {
                "証拠": _pick(2, 証拠状態),
                "ライフサイクル": _pick(3, ライフサイクル状態),
                "伝播": _pick(4, 伝播状態),
            }
        elif cur is not None and len(cells) >= 2:
            # 詳細子表 | 項目 | 記入 | 行: 項目 cell の英語 prefix で必須項目を同定
            item = cells[0]
            for kkey in DEC_REQUIRED_ITEMS:
                if item.startswith(kkey):
                    details[cur][kkey] = cells[1]
                    break
    return axes, details, d15


def check_propagation(doc_lines, docs):
    """U4 Gate8（--lock・MAJ-08→MAJ-01 で軸別化）: 15 の DEC を軸別に構造 parse し伝播を機械照合。
    旧穴（Codex :328）: 全文から PROPAGATING 文字を探すだけ＝CONFIRMED と書けば伝播未実施でも
    PASS・かつ 00 凡例に PROPAGATING を書くと全案件 誤 BLOCK。
    新（MAJ-01・BLK-1/2）: 15 の DEC 索引（軸別多列・位置固定）／詳細子表のみ parse（legend 免疫）＝
      (a) 詳細子表の伝播必須6項目 存在＆非空（record 完全性・全 DEC）
      (b) 軸別伝播ゲート＝軸B∈{DEPRECATED,SUPERSEDED} は伝播完了を要さず skip（証拠と無関係の終端）／
          軸B=ACTIVE ∧ 軸A=CONFIRMED のときだけ 軸C∈{反映済,確認済,N/A} を要求
          （＝CONFIRMED×DEPRECATED も UNKNOWN×SUPERSEDED も誤 BLOCK されない＝直交／
            軸A=CONFIRMED∧軸C=未反映 は正当な中間状態・LOCK だけを軸C で縛る）
      (c) affected_documents 実在。散文/00凡例の状態語は非対象＝legend 免疫の核。"""
    print(f"\n{'='*70}\n■ U4_伝播  [Gate8 Decision伝播・軸別構造parse・--lock]\n"
          f"  注: 15 の DEC 索引/子表のみ検査(legend免疫)。CONFIRMED×ACTIVE は反映済/確認済/N-A 必須・終端は伝播不問\n{'-'*70}")
    axes, details, d15 = _dec_index_and_details(doc_lines, docs)
    if d15 is None:
        print("  – 15 が無い → skip（存在は U6 が担当）")
        return 0
    doc_nums = {os.path.basename(d)[:2] for d in docs}   # 実在文書番号 set（affected 実在照合用）
    lock_ok_c = set(PROPAGATION_DONE) | {"N/A"}          # 反映済/確認済/N/A（伝播不要）で LOCK 可
    blocking = 0
    for dec in sorted(axes):
        ax = axes[dec]
        axA, axB, axC = ax["証拠"], ax["ライフサイクル"], ax["伝播"]
        det = details.get(dec, {})
        # (a) 必須6項目の存在＆非空（record 完全性・全 DEC）
        for item in DEC_REQUIRED_ITEMS:
            v = det.get(item)
            if not (isinstance(v, str) and v.strip()):
                print(f"  ✗BLOCK {dec} の伝播必須項目『{item}』が欠落/空（原則7・詳細子表に記入せよ）")
                blocking += 1
        # 索引の軸別多列が読めているか（軸Bは終端判定の要＝欠落は BLOCK）
        if axB is None:
            print(f"  ✗BLOCK {dec} の索引にライフサイクル軸(軸B: ACTIVE/DEPRECATED/SUPERSEDED)が位置固定で読めない")
            blocking += 1
        # (b) 軸別伝播ゲート（B1: 終端は skip／B2: 証拠軸と伝播軸を分離し CONFIRMED×ACTIVE のみ縛る）
        if axB in ライフサイクル終端:
            pass  # DEPRECATED/SUPERSEDED は伝播完了を要さない（証拠が CONFIRMED でも誤 BLOCK しない）
        elif axA == "CONFIRMED" and axB == "ACTIVE":
            if axC not in lock_ok_c:
                print(f"  ✗BLOCK {dec} は CONFIRMED×ACTIVE だが 伝播(軸C)『{axC}』が 反映済/確認済/N/A でない"
                      f"（証拠が揃い現行なら全文書へ反映しきってから LOCK・確定と書けば伝播未実施で通る穴）")
                blocking += 1
        # （PROVISIONAL/UNKNOWN や ACTIVE×未反映 は正当な中間状態＝伝播完了を要求しない・B2）
        # (c) affected_documents 実在（B4: ISO 日付を除去 → 他桁非隣接の2桁 → 00–18 限定 → 実在照合）
        ad = det.get("affected_documents", "")
        if ad:
            stripped = re.sub(r"\d{4}[-/]\d{2}[-/]\d{2}", " ", ad)   # 2026-07-19 等の日付ノイズを殺す
            for m in re.finditer(r"(?<!\d)\d{2}(?!\d)", stripped):
                nn = m.group(0)
                if "00" <= nn <= "18" and nn not in doc_nums:
                    print(f"  ✗BLOCK {dec} affected_documents の {nn} に対応する {nn}_*.md が無い（架空文書）")
                    blocking += 1
    if blocking == 0:
        print("  ✅ pass（DEC 軸別・CONFIRMED×ACTIVE は反映完了・終端は伝播不問・affected 実在／00 凡例は非対象＝legend免疫）")
    else:
        print(f"  ⛔ BLOCK {blocking} 件（DEC 詳細子表を埋め・軸別状態を正し・伝播しきってから LOCK する）")
    return blocking


def check_p0_core(target, docs):
    """U6 Gate0（--lock）：P0 核（00/01/15）が実在するか（存在チェック）。"""
    print(f"\n{'='*70}\n■ U6_P0核の存在  [Gate0 文書存在・--lock]\n"
          f"  注: プロダクト宣言(00)/憲法(01)/台帳(15) は設計の土台。無ければ LOCKED 不可\n{'-'*70}")
    basenames = [os.path.basename(d) for d in docs]
    blocking = 0
    for num, name in sorted(P0核.items()):
        found = any(b.startswith(f"{num}_") for b in basenames)
        if found:
            print(f"  ✅ {num}_ ({name}) 実在")
        else:
            print(f"  ✗BLOCK {num}_ ({name}) が無い")
            blocking += 1
    return blocking


def _is_boilerplate(line):
    """見出し/メタ/凡例/区切り/更新ログ 等の "中身でない" 行か。"""
    s = line.strip()
    if not s:
        return True
    if s.startswith("#") or s.startswith(">") or s.startswith("---"):
        return True
    if re.match(r"^\|[\s:|-]+\|$", s):  # テーブル区切り
        return True
    # メタ行（文書ID / version / 作成者 / 最終更新 / 更新ログ見出し）
    # ★段2: 上位/関連/役割/層 も文書ヘッダのメタ（＝中身ではない）。
    #   旧実装はここが漏れており、本文を全部消しても「- 上位：…」1 行が"中身"に数えられ、
    #   16/18 を空洞化しても S2-C1 が通ってしまった（実測で発見）。
    if re.match(r"^-?\s*(文書ID|version|作成者|承認者|最終更新|上位|関連|役割|層)"
                r"\s*(文書)?\s*[：:]", s):
        return True
    return False


def _doc_by_prefix(doc_lines, docs, prefix):
    for d in docs:
        if os.path.basename(d).startswith(f"{prefix}_"):
            return d
    return None


def check_p0_structure(doc_lines, docs):
    """U7（--lock・MAJ-01）：P0 核が "見出しだけ/未記入" でないかを構造で確かめる。
    存在（U6）だけでは中身空の 00/01/15 が seal を通ってしまうのを塞ぐ。
    phrasing 変異に強い頑健な signal だけを機械化する:
      1. どの文書にも未記入プレースホルダ 〔 が残っていない（authored 済み）
      2. 00/01/15 に "中身の行"（見出し/メタ以外）が最低1行ある（見出しだけを落とす）
      3. 02 に 証拠状態(軸A)＋MoSCoW（状態 signal）がある
      4. 15 に 状態軸(軸A証拠/軸Bライフサイクル)がある（生きた台帳の実体）
    ※ per-BUS の Given/When/Then 完全性・要件ID対応は機械化しない（過検知回避・規律で担保）。"""
    print(f"\n{'='*70}\n■ U7_P0核の実質  [構造・--lock]\n"
          f"  注: 存在だけでなく中身（未記入〔〕なし・見出しだけでない・状態軸あり）を確かめる\n{'-'*70}")
    blocking = 0

    # 1. 未記入プレースホルダ 〔 の残存（全文書）
    for doc in docs:
        base = os.path.basename(doc)
        for i, line in enumerate(doc_lines[doc], 1):
            if PLACEHOLDER_CHAR in line:
                print(f"  ✗BLOCK 未記入プレースホルダ 〔〕 残 [{base}:{i}] {line.strip()[:80]}")
                blocking += 1

    # 2. P0 核が見出し/メタだけでない（中身の行 ≥1）
    for prefix, name in sorted(P0核.items()):
        d = _doc_by_prefix(doc_lines, docs, prefix)
        if d is None:
            continue  # 存在欠落は U6 が担当
        body = [ln for ln in doc_lines[d] if not _is_boilerplate(ln)]
        if not body:
            print(f"  ✗BLOCK {prefix}_ ({name}) が見出し/メタのみ＝中身が無い")
            blocking += 1

    # 3. 02（業務要件）の状態 signal（軸A 証拠状態 + MoSCoW 優先度）
    d02 = _doc_by_prefix(doc_lines, docs, "02")
    if d02 is not None:
        text02 = "\n".join(doc_lines[d02])
        has_state = any(s in text02 for s in 証拠状態)
        has_moscow = any(m in text02 for m in MOSCOW)
        if not (has_state and has_moscow):
            miss = []
            if not has_state:
                miss.append("証拠状態(軸A: CONFIRMED/PROVISIONAL/UNKNOWN)")
            if not has_moscow:
                miss.append("MoSCoW(Must/Should等)")
            print(f"  ✗BLOCK 02 業務要件に状態 signal（軸A証拠＋優先度）が無い（欠: {', '.join(miss)}）")
            blocking += 1

    # 4. 15（台帳）に状態軸がある（生きた台帳の実体・軸A証拠 or 軸Bライフサイクル）
    d15 = _doc_by_prefix(doc_lines, docs, "15")
    if d15 is not None:
        text15 = "\n".join(doc_lines[d15])
        if not any(s in text15 for s in 状態signal語):
            print(f"  ✗BLOCK 15 台帳に状態軸(CONFIRMED/PROVISIONAL/UNKNOWN/ACTIVE 等)が無い＝空の台帳")
            blocking += 1

    if blocking == 0:
        print("  ✅ pass（未記入〔〕0・P0核に中身あり・02状態軸/15台帳の実体あり）")
    else:
        print(f"  ⛔ BLOCK {blocking} 件（未記入 or 見出しだけ or 状態軸欠落。中身を埋めてから LOCK）")
    return blocking


def _change_kind(target):
    """出自 manifest（_spec-input.json）の change_kind を返す。欠落/壊れ/非文字列＝既定「新規」
    （カード不要）。manifest 自体の健全性は U8 が別途担保するのでここでは既定に倒すだけ。"""
    data, has, err = load_json_file(os.path.join(target, INPUT_MANIFEST), "出自 manifest")
    if not has or err or not isinstance(data, dict):
        return "新規"
    ck = data.get("change_kind", "新規")
    return ck if isinstance(ck, str) else "新規"


def _heading_level(line):
    """markdown 見出しなら # の数（レベル）、でなければ None。"""
    m = re.match(r"^(#+)\s", line)
    return len(m.group(1)) if m else None


def _slice_section(lines, signal):
    """signal 語を含む見出し行から、同レベル以上の次の見出し直前までを返す（見つからなければ None）。"""
    start = start_level = None
    for i, ln in enumerate(lines):
        lvl = _heading_level(ln)
        if lvl is not None and signal in ln:
            start, start_level = i, lvl
            break
    if start is None:
        return None
    end = len(lines)
    for j in range(start + 1, len(lines)):
        lvl = _heading_level(lines[j])
        if lvl is not None and lvl <= start_level:
            end = j
            break
    return lines[start:end]


def _card_subsection_body(section_lines, signal):
    """カード節の中から signal（上流整合/反転リスト）の小節 body 行を返す（小節見出し不在＝None）。"""
    sub = _slice_section(section_lines, signal)
    if sub is None:
        return None
    return sub[1:]  # 小節見出し行そのものを落とす＝body だけ


def _card_body_filled(body, unfilled_re=_CARD_NA_LINE_RE):
    """小節 body に実記入の行が 1 つでも在るか（見出し・引用・注・表の区切り・〔〕・N/A の行は数えない）。"""
    in_comment = False
    for ln in body:
        s = ln.strip()
        if in_comment:
            if "-->" in s:
                in_comment = False
            continue
        if "<!--" in s:
            in_comment = "-->" not in s
            continue
        if not s or s.startswith("#") or s.startswith(">") or _TABLE_SEP_RE.match(s):
            continue
        core = _LIST_MARKER_RE.sub("", s).strip()
        if not core or PLACEHOLDER_CHAR in core or unfilled_re.match(core):
            continue
        return True
    return False


_DM_HEAD_RE = re.compile(r"^##\s*6\.\s*決定照合")


def check_decision_match_section(doc_lines, docs):
    """U9（--lock・警告だけ）: 15 §6「決定照合（型の外の owner 決定との照合）」の記入。
    節が無い（型 1.8 以前から起こした既存の案件）＝何もしない／
    節が在って表が空＝WARN。照合の結果で seal は止めない＝常に 0 を返す。"""
    print(f"\n{'='*70}\n■ U9_決定照合の記入  [15 §6・--lock・警告だけ＝止めない]\n{'-'*70}")
    d15 = _doc_by_prefix(doc_lines, docs, "15")
    lines = doc_lines[d15] if d15 is not None else []
    start = next((i for i, ln in enumerate(lines) if _DM_HEAD_RE.match(ln.strip())), None)
    if start is None:
        print("  ℹ 15 に §6 決定照合の節が無い（型 1.8 以前の案件）＝見ない")
        return 0
    rows = 0
    for ln in lines[start + 1:]:
        t = ln.strip()
        if t.startswith("#"):
            break
        if re.match(r"^[-*]\s*未照合", t):
            print("  ℹ 未照合と明記されている（照合の口が在る repo なら封の入口 seal.py が止める）")
            return 0
        if t.startswith("|") and not re.match(r"^\|[\s|:-]*\|$", t):
            cells = [c.strip() for c in t.strip("|").split("|")]
            if cells and cells[0] and not cells[0].startswith("決定（id"):
                rows += 1
    if rows == 0:
        print("  ⚠ WARN 15 §6 決定照合が空（decision_match.py の結果を写すか、照合して 0 件なら"
              "「関係なし N 件」を 1 行書く）＝seal は止めない")
    else:
        print(f"  ✅ 記入 {rows} 行")
    return 0


def check_card_presence(target, doc_lines, docs):
    """#6（--lock・改修時のみ）: 改修影響整合カード（A上流整合/B反転リスト/C歯の失効）が 02 に在り、
    〔〕/空/N/A でなく実記入されているか。change_kind=="改修" の時だけ発火し、
    無い／削除／未記入なら ✗BLOCK(exit1)。新規/欠落 change_kind は素通り（普段スムーズ）。
    削除耐性: 節ごと消しても『節が無い』で BLOCK＝owner 決定 B。block 数を返す。
    C（R4・歯の失効）は「この根治で不要になる/意味が変わる既存の歯」を {畳む/据え置く/上書き} で仕分ける項＝
    A/B と違い「なし」明記で通す（honest-drift・_CARD_C_NA_LINE_RE）＝add 一方向でなく根治で歯を畳む問いを毎改修で強制。"""
    ck = _change_kind(target)
    print(f"\n{'='*70}\n■ 改修影響整合カード presence  [#6 改修時必須・--lock]\n"
          f"  注: change_kind={ck!r}。改修時のみ A上流整合/B反転リスト/C歯の失効 の実記入を強制（削除しても赤）\n{'-'*70}")
    if ck not in ("改修", "新規"):
        print(f"  ✗BLOCK {INPUT_MANIFEST} の change_kind『{ck}』が不正（改修|新規 のみ・fail-close）")
        return 1
    if ck != "改修":
        print("  ✅ skip（change_kind≠改修＝新規/waived はカード不要）")
        return 0

    d02 = _doc_by_prefix(doc_lines, docs, "02")
    if d02 is None:
        print("  ✗BLOCK 02（業務要件）が無い＝改修影響整合カードを載せる文書が不在")
        return 1
    section = _slice_section(doc_lines[d02], CARD_SECTION_SIGNAL)
    if section is None:
        print(f"  ✗BLOCK 02 に『{CARD_SECTION_SIGNAL}』節が無い（削除/未作成）"
              f"＝改修は上流整合A・反転リストB を宣言せよ（削除耐性）")
        return 1

    blocking = 0
    for sig, label, unfilled_re in (
        (CARD_A_SIGNAL, "A 上流整合", _CARD_NA_LINE_RE),
        (CARD_B_SIGNAL, "B 反転リスト", _CARD_NA_LINE_RE),
        (CARD_C_SIGNAL, "C 歯の失効", _CARD_C_NA_LINE_RE),  # R4: なし明記で通す（honest-drift）
    ):
        body = _card_subsection_body(section, sig)
        if body is None:
            print(f"  ✗BLOCK カード {label}（『{sig}』）の小節が無い")
            blocking += 1
        elif not _card_body_filled(body, unfilled_re):
            print(f"  ✗BLOCK カード {label}（『{sig}』）が未記入（空/N/A/〔〕）＝改修の実体を書け")
            blocking += 1
    if blocking == 0:
        print("  ✅ pass（改修影響整合カード A・B・C が実記入・〔〕/N/A なし）")
    return blocking


def validate_config(config_data):
    """per-case config を schema 相当で実行時検証（MAJ-05）。 error 文字列のリストを返す。
    jsonschema 依存を避け、schema（_spec-check-config.schema.json）の要件を hand-roll で担保。"""
    errs = []
    if not isinstance(config_data, dict):
        return ["config の root が object でない"]
    if "findings" not in config_data:
        errs.append("必須キー『findings』が無い")
    # _about（意味検査不要の明示 waiver・MAJ-09）は任意だが在れば非空 string
    about = config_data.get("_about")
    if about is not None and not (isinstance(about, str) and about.strip()):
        errs.append("『_about』が空/非文字列（意味検査不要の理由を書くか、キー自体を外す）")
    findings = config_data.get("findings", [])
    if not isinstance(findings, list):
        errs.append("『findings』が配列でない")
        findings = []
    seen = set()
    allowed = {"key", "正解", "dead", "note"}
    for i, f in enumerate(findings):
        if not isinstance(f, dict):
            errs.append(f"findings[{i}] が object でない")
            continue
        for req in ("key", "正解", "dead", "note"):
            if req == "dead":
                continue
            v = f.get(req)
            if not (isinstance(v, str) and v.strip()):
                errs.append(f"findings[{i}] の必須『{req}』が欠落/空")
        key = f.get("key", "")
        if key and not re.match(r"^F[0-9]+", str(key)):
            errs.append(f"findings[{i}] key『{key}』が F<数字>… 形式でない")
        if key in seen:
            errs.append(f"findings[{i}] key『{key}』が重複")
        seen.add(key)
        dead = f.get("dead")
        if not isinstance(dead, list) or not dead:
            errs.append(f"findings[{i}] 『dead』が空/配列でない（最低1つの正規表現が要る）")
        else:
            for p in dead:
                if not isinstance(p, str):
                    errs.append(f"findings[{i}] dead に非文字列")
                    continue
                try:
                    re.compile(p)
                except re.error as e:
                    errs.append(f"findings[{i}] dead 正規表現が不正『{p}』: {e}")
        extra = set(f) - allowed
        if extra:
            errs.append(f"findings[{i}] に未知キー {sorted(extra)}")
    return errs


# ── 15 §6（決定照合）の読み方。封の入口 seal.py もここから借りる（読み方が 2 つ在ると、封が「覆す」と読んで通した行を検査が見落とす）。
_HEAD = re.compile(r"^(#{1,6})\s*(.*?)\s*#*\s*$")
_SEC6 = re.compile(r"(?:§\s*6(?!\d)|^6[.．](?!\d)|決定照合)")
_TABLE = re.compile(r"^\s*\|")
_TABLE_SEP = re.compile(r"^\s*\|[\s:\-|]+\|?\s*$")
_SEP = re.compile(r"→|->|:|：")
_PAREN = re.compile(r"（[^（）]*）|\([^()]*\)")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")
# 節の中で照合の行として読まない行（空行・見出し・注・区切り線）。これ以外の地の文は形の決まらない行。
_NOTE = re.compile(r"^\s*(?:$|#|>|<!--.*-->\s*$|(?:-{3,}|\*{3,}|_{3,})\s*$)")


class Section6Error(ValueError):
    """§6 の見出しが 1 つに決まらない。"""


def _cells(line):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def section6(lines):
    """§6 の節の中の行を (行番号, 行) で返す。節が無ければ None。当たる見出しが 2 つ以上なら止める。"""
    heads = [(i, len(m.group(1)), m.group(2)) for i, ln in enumerate(lines)
             if (m := _HEAD.match(ln))]
    hits = [h for h in heads if _SEC6.search(h[2])]
    if len(hits) > 1:
        names = "、".join(f"{i + 1} 行目「{t}」" for i, _, t in hits)
        raise Section6Error(f"§6（決定照合）に当たる見出しが 2 つ以上ある（{names}）＝どれを照らすか決まらない。"
                    "§6 の見出しを 1 つにし、ほかの見出しから「§6」「6.」「決定照合」を外す")
    if not hits:
        return None
    start, level, _ = hits[0]
    end = next((i for i, lv, _ in heads if i > start and lv <= level), len(lines))
    return [(j + 1, lines[j]) for j in range(start + 1, end)]


def _after_last_sep(body):
    """括弧の外の最後の区切り（→ -> : ：）の後ろ。括弧の中の区切り（「（理由: …）」）は見ない。"""
    masked = _PAREN.sub(lambda m: "＿" * len(m.group(0)), body)
    cut = 0
    for m in _SEP.finditer(masked):
        cut = m.end()
    return body[cut:].strip()


def rows_of(body):
    """節の行を (行番号, 行の字, 扱いを見る字) の並びと、形の決まらない地の文の (行番号, 行) の並びにする。
    表の見出しの行と区切りは除く。「扱い」の列が無い表の行は扱いを見る字を空にする（済みでない）。"""
    out, loose, header, col = [], [], None, None
    for no, ln in body:
        if _TABLE.match(ln):
            if _TABLE_SEP.match(ln):
                continue
            cells = _cells(ln)
            if header is None:
                header = cells
                col = next((k for k, c in enumerate(cells) if "扱い" in c), None)
                continue
            look = cells[col] if col is not None and col < len(cells) else ""
            out.append((no, ln.strip(), look))
        else:
            header = col = None
            if _ITEM.match(ln):
                item = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", ln)
                out.append((no, ln.strip(), _after_last_sep(item)))
            elif not _NOTE.match(ln):
                loose.append((no, ln.strip()))
    return out, loose


# 「旧決定の差し替えは無い」と読む値の閉じた形: 語ちょうどだけ。理由や括弧が付いた値・空・読めない値は在る側へ倒す
# （「なし（DEC-000 は廃止）」「（DEC-000）」を無いと読んで素通しした）。
_NO_SUPERSEDES = {"なし", "無し", "無", "該当なし", "N/A", "None", "-", "—", "–"}
_DECISION_ID_RE = re.compile(r"(?<![A-Za-z])[A-Z]+-\w*\d")
# 「項目：値」の行（箇条・番号・印なし）。項目は短い名だけ（説明の文を項目と読まない）。
_FIELD_RE = re.compile(r"^(?:(?:[-*+]|\d+[.)])\s+)?([^:：。>|]{1,40})[:：](.*)$")
_SUPERSEDED_VALUE_RE = re.compile(r"^SUPERSEDED(?![A-Za-z])")
_OVERTURN_RE = re.compile(r"^[`*\s]*覆す")


def _names_superseded(value):
    return value.strip("`*。 \t") not in _NO_SUPERSEDES


def _line_supersedes(line):
    t = line.strip()
    if t.startswith("|"):
        cells = _cells(t)
        if _DECISION_ID_RE.search(t) and any(_SUPERSEDED_VALUE_RE.match(c.strip("`* ")) for c in cells):
            return True
        if "supersedes" in cells[0]:
            return _names_superseded(cells[1] if len(cells) > 1 else "")
    else:
        field = _FIELD_RE.match(t)
        if field and "supersedes" in field.group(1):
            return _names_superseded(field.group(2))
        if field and _SUPERSEDED_VALUE_RE.match(field.group(2).strip("`* ")):
            return True
        if t.startswith(">"):
            return False
    return bool(_DECISION_ID_RE.search(t) and re.search(r"supersedes(?!\s*の対象で(?:は)?ない)|を\s*`?supersede`?(?!s|\s*しない)", t))


def has_superseded_decision(doc_lines):
    """旧決定の差し替えが在れば最初の行の「file:行番号」、無ければ None。項目の名や説明文に語が在るだけでは立てない。立てるのは
    ①`supersedes` の行（表・箇条）の値が「なし」ちょうどでない ②決定などの id が在る表の行か「項目：値」の値が SUPERSEDED
    ③15 §6 の扱いが「覆す」（封と同じ読み方 rows_of） ④文が supersedes と決定の id を並べている。"""
    for name, lines in doc_lines.items():
        for no, line in enumerate(lines, 1):
            if _line_supersedes(line):
                return f"{name}:{no}"
        if os.path.basename(name).startswith("15"):
            try:
                body = section6(lines) or []
            except Section6Error:
                return f"{name}（§6 の見出しが 2 つ以上）"
            for no, _, look in rows_of(body)[0]:
                if _OVERTURN_RE.match(look):
                    return f"{name}:{no}"
    return None


def check_supersedes_config(doc_lines, config_has, config_findings, config_data):
    """U8b（--lock・MAJ-05 + MAJ-09 硬化）：15 台帳に supersedes（旧決定差し替え）が在るのに
    per-case config が無い or 空 config で意味検査を silent 迂回している → BLOCK。
    意味検査が不要なら findings 空 + 非空 _about（理由）を明示する（黙った空迂回は塞ぐ）。"""
    where = has_superseded_decision(doc_lines)
    if not where:
        return 0
    print(f"\n{'='*70}\n■ U8b_supersedes意味検査  [--lock]\n"
          f"  注: 旧決定の差し替え(supersedes)が在る（{where}）＝旧意味残存を per-case config で機械検査せよ\n{'-'*70}")
    if not config_has:
        print("  ✗BLOCK supersedes が在るのに per-case config (_spec-check-config.json) が無い"
              "＝旧意味残存を機械検査していない。config を author するか、"
              "不要なら findings 空 + _about に理由の config を置く。"
              "\n    差し替えが無い案件で止まった時は、上の行を直す（supersedes の値は『なし』とだけ書き、理由や括弧を付けない）。")
        return 1
    # MAJ-09: findings 空なら _about waiver を必須にする（空 config `{"findings":[]}` の silent 迂回を塞ぐ）
    if not config_findings:
        about = (config_data or {}).get("_about")
        if not (isinstance(about, str) and about.strip()):
            print("  ✗BLOCK supersedes 有・config の findings が空なのに _about（意味検査不要の理由）が無い"
                  "＝空 config で意味検査を silent 迂回している。findings を author するか、"
                  "不要なら _about に理由を明記せよ（黙った空迂回は塞ぐ）。")
            return 1
        print(f"  ✅ pass（findings 空だが _about で意味検査不要を明示: {str(about).strip()[:50]}）")
        return 0
    print(f"  ✅ pass（config 有り・findings {len(config_findings)} 件で意味検査済）")
    return 0


def validate_manifest(target):
    """U8（--lock・MAJ-02）：設計書の出自 manifest を検査。 (block, exit2) を返す。
    出自（hearing 由来 or 直接発火）を宣言していること＝「どこから来た設計書か」を機械で残す。"""
    print(f"\n{'='*70}\n■ U8_出自manifest  [--lock]\n"
          f"  注: 設計書の出自（要件カード由来 or owner 直接発火）を {INPUT_MANIFEST} で宣言する\n{'-'*70}")
    path = os.path.join(target, INPUT_MANIFEST)
    data, has, err = load_json_file(path, "出自 manifest")
    if not has:
        print(f"  ✗BLOCK 出自 manifest {INPUT_MANIFEST} が無い"
              f"（hearing 由来なら req_map+未移送0 / 直接発火なら owner waived を宣言）")
        return 1, False
    if err:
        print(f"  ⛔ 出自 manifest が壊れている（JSON parse error）→ 設定エラー")
        return 0, True  # exit 2
    prov = data.get("provenance")
    if prov not in ("hearing", "direct_fire"):
        print(f"  ✗BLOCK provenance『{prov}』が hearing/direct_fire でない")
        return 1, False
    block = 0
    if prov == "hearing":
        h = data.get("hearing") or {}
        ref = h.get("requirements_ref")
        if not (isinstance(ref, str) and ref.strip()):
            print("  ✗BLOCK hearing.requirements_ref（要件カードの参照）が空")
            block += 1
        elif not _resolve_ref_exists(target, ref):
            # MAJ-10: 非空でも架空 path なら出自が捏造＝BLOCK（絶対/target 相対/案件の在る repo 相対で解決）
            print(f"  ✗BLOCK hearing.requirements_ref が指すファイルが実在しない: {ref!r}"
                  f"（架空の出自。絶対 path / 案件dir 相対 / 案件の在る repo 相対のいずれかで実在させよ）")
            block += 1
        if not (isinstance(h.get("version_or_hash"), str) and h.get("version_or_hash").strip()):
            print("  ✗BLOCK hearing.version_or_hash（要件カードの版/hash）が空")
            block += 1
        req_map = h.get("req_map")
        if not (isinstance(req_map, dict) and req_map):
            print("  ✗BLOCK hearing.req_map（要件ID→反映先文書の対応表）が空")
            block += 1
        if h.get("unmigrated") != 0:
            print(f"  ✗BLOCK hearing.unmigrated が 0 でない（未移送 {h.get('unmigrated')} 件＝要件脱落）")
            block += 1
    else:  # direct_fire
        df = data.get("direct_fire") or {}
        if not (isinstance(df.get("waived_by"), str) and df.get("waived_by").strip()):
            print("  ✗BLOCK direct_fire.waived_by（hearing 不要と判断した人）が空")
            block += 1
        if not (isinstance(df.get("reason"), str) and df.get("reason").strip()):
            print("  ✗BLOCK direct_fire.reason（hearing を経ない理由）が空")
            block += 1
    if block == 0:
        print(f"  ✅ pass（出自 = {prov}）")
    return block, False


# ─────────────────────────────────────────────────────────────
# 型/案件の身元境界（MAJ-04）: stamp / 型モード / 出自照合 / receipt consume
# ─────────────────────────────────────────────────────────────

def stamp_target_files(target):
    """型パッケージの自己完全性で hash する (relpath, abspath) を昇順で返す。
    生成物・自己 marker・テスト・ephemeral（__pycache__ / .pytest_cache / .pyc）を除く。"""
    out = []
    for root, dirs, files in os.walk(target):
        dirs[:] = [d for d in dirs if d not in STAMP_EXCLUDE_DIRS]
        for fn in files:
            if fn in STAMP_EXCLUDE_NAMES:
                continue
            if fn.endswith(".pyc"):
                continue
            if fn.startswith("test_") and fn.endswith(".py"):
                continue
            ap = os.path.join(root, fn)
            rel = os.path.relpath(ap, target).replace(os.sep, "/")
            out.append((rel, ap))
    return sorted(out, key=lambda x: x[0])


def compute_manifest(target):
    """型パッケージの files マップ（relpath→sha256）と manifest_hash を計算。
    manifest_hash = files(sorted JSON) の sha256＝言い抜けできない content-hash。"""
    files = {}
    for rel, ap in stamp_target_files(target):
        with open(ap, "rb") as fh:
            files[rel] = hashlib.sha256(fh.read()).hexdigest()
    manifest_hash = hashlib.sha256(
        json.dumps(files, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return files, manifest_hash


def _placeholder_missing_docs(docs, doc_lines):
    """各 NN_*.md にプレースホルダ 〔 が最低1つ残るか。全消失した doc の basename を返す。"""
    return [os.path.basename(d) for d in docs
            if not any(PLACEHOLDER_CHAR in ln for ln in doc_lines[d])]


def run_stamp(target, docs, doc_lines):
    """--stamp（型モード専用・B3 gate）: 承認済み型編集の後に files/manifest_hash を再計算し
    template_version を bump。無審査の洗浄機にしない＝プレースホルダ全消失があれば拒否 + 変更 diff 出力。
    戻り値 = exit code。"""
    missing = _placeholder_missing_docs(docs, doc_lines)
    if missing:
        print(f"⛔ --stamp 拒否: プレースホルダ 〔 が全消失した NN 文書 {missing}"
              f"（案件として埋まった疑い＝型を stamp しない。型内容変更は PR のレビューで担保）",
              file=sys.stderr)
        return 2
    tpl_path = os.path.join(target, TEMPLATE_MARKER)
    prev, has, err = load_json_file(tpl_path, "型 marker")
    if has and err:
        print(f"⛔ 既存 {TEMPLATE_MARKER} が壊れている（JSON parse error）→ 直してから再 stamp", file=sys.stderr)
        return 2
    prev_ver = (prev or {}).get("template_version") if prev else None
    if prev_ver:
        try:
            major, minor = str(prev_ver).split(".")[:2]
            new_ver = f"{int(major)}.{int(minor) + 1}"
        except Exception:
            new_ver = "1.0"
    else:
        new_ver = "1.0"
    files, manifest_hash = compute_manifest(target)
    # B3: 変更 diff を出力（人間/owner レビュー用）
    if prev and not err:
        old_files = prev.get("files", {})
        added = sorted(k for k in files if k not in old_files)
        removed = sorted(k for k in old_files if k not in files)
        changed = sorted(k for k in files if k in old_files and old_files[k] != files[k])
        if added or removed or changed:
            print("■ --stamp 変更 diff（人間レビュー用・型内容変更は PR で）")
            for k in added:
                print(f"  + {k}")
            for k in removed:
                print(f"  - {k}")
            for k in changed:
                print(f"  ~ {k}")
    marker = {
        "kind": "template",
        "template_version": new_ver,
        "gate_version_min": GATE_VERSION,
        "files": files,
        "manifest_hash": manifest_hash,
        "stamped_at": datetime.now().isoformat(timespec="seconds"),
    }
    try:
        with open(tpl_path, "w", encoding="utf-8") as fh:
            json.dump(marker, fh, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"⛔ {TEMPLATE_MARKER} の書き込みに失敗: {e}", file=sys.stderr)
        return 2
    print(f"🧾 {TEMPLATE_MARKER} を stamp（version {new_ver} / {len(files)} files / "
          f"manifest {manifest_hash[:12]}…）")
    return 0


def run_template_checks(target, docs, doc_lines):
    """型モード（型が汎用マスターのまま汚れていないことを保証）。word check/U5/U7 案件系は走らせない。
    歯①プレースホルダ在 ②自己完全性ハッシュ照合。戻り値 = exit code。"""
    print(f"\n{'='*70}\n■ 型モード  [型パッケージの純度・word check 非適用]\n"
          f"  注: 型は禁止語を凡例で正当に踏む＝word check 除外。歯=プレースホルダ在 + 自己完全性\n{'-'*70}")
    block = 0
    # 歯① プレースホルダ在（案件モード U7 の逆・全消失＝埋められた疑い＝攻撃①）
    missing = _placeholder_missing_docs(docs, doc_lines)
    for base in missing:
        print(f"  ✗BLOCK 型なのに 〔 プレースホルダが全消失 [{base}]＝具体内容で埋まった疑い（攻撃①）")
        block += 1
    if not missing:
        print(f"  ✅ 歯①: 全 {len(docs)} NN 文書にプレースホルダ 〔 在")
    # 歯② 自己完全性
    tpl_path = os.path.join(target, TEMPLATE_MARKER)
    marker, has, err = load_json_file(tpl_path, "型 marker")
    if not has:
        print(f"  ✗BLOCK 型 marker {TEMPLATE_MARKER} が無い（canonical/型は --stamp で身元を刻む＝必須）")
        block += 1
    elif err:
        print(f"  ⛔ 型 marker {TEMPLATE_MARKER} が壊れている（JSON parse error）→ 設定エラー")
        return 2
    else:
        recorded = marker.get("files", {})
        files_now, manifest_now = compute_manifest(target)
        mism = [k for k in sorted(set(recorded) | set(files_now))
                if recorded.get(k) != files_now.get(k)]
        if mism:
            print(f"  ✗BLOCK 自己完全性不一致 {len(mism)} 件（版bump忘れ or 非承認改変）: {mism[:8]}")
            print(f"         → 承認済み編集なら `python3 {os.path.basename(__file__)} <型dir> --stamp` で版を上げ直す")
            block += len(mism)
        elif marker.get("manifest_hash") != manifest_now:
            print(f"  ✗BLOCK manifest_hash 不一致（files は一致だが集約 hash がズレ＝marker 手改変の疑い）")
            block += 1
        else:
            print(f"  ✅ 歯②: 自己完全性一致（{len(files_now)} files / manifest {manifest_now[:12]}…）")
    if block == 0:
        print(f"  ✅ PASS（型モード: プレースホルダ在・自己完全性一致）")
        return 0
    print(f"  ⛔ FAIL（型モード: BLOCK {block} 件）→ 型に案件内容が混ざった/版bump忘れ")
    return 1


def check_provenance(target, against_dir):
    """案件モード --lock: 生成 manifest の generated_from を canonical 型の現行値と照合（攻撃③）。
    canonical 到達不能=BLOCK（B5: seal は canonical 到達文脈で）。戻り値 (block, exit2)。"""
    print(f"\n{'='*70}\n■ 出自照合  [案件の生成元＝型 version+hash 一致・--lock]\n"
          f"  注: 古い型から生成した案件を seal させない（攻撃③）。canonical 到達不能なら BLOCK\n{'-'*70}")
    inst, ihas, ierr = load_json_file(os.path.join(target, INSTANCE_MARKER), "生成 manifest")
    if not ihas:
        print(f"  ✗BLOCK 生成 manifest {INSTANCE_MARKER} が無い（案件は gen_spec_case.py で起こす）")
        return 1, False
    if ierr:
        print(f"  ⛔ 生成 manifest {INSTANCE_MARKER} が壊れている（JSON parse error）→ 設定エラー")
        return 0, True
    gf = inst.get("generated_from") or {}
    tpl, thas, terr = load_json_file(os.path.join(against_dir, TEMPLATE_MARKER), "canonical 型 marker")
    if not thas:
        print(f"  ✗BLOCK canonical 型に到達不能（{against_dir}/{TEMPLATE_MARKER} が無い）"
              f"＝seal は canonical 型に届く所で走らせる（--against <型dir> で明示も可）")
        return 1, False
    if terr:
        print(f"  ⛔ canonical 型 marker が壊れている（JSON parse error）→ 設定エラー")
        return 0, True
    block = 0
    if gf.get("template_version") != tpl.get("template_version"):
        print(f"  ✗BLOCK 出自 version 不一致: 案件 generated_from={gf.get('template_version')} "
              f"≠ 現行型={tpl.get('template_version')}（古い型から生成＝攻撃③。最新型で再生成せよ）")
        block += 1
    if gf.get("manifest_hash") != tpl.get("manifest_hash"):
        print(f"  ✗BLOCK 出自 manifest_hash 不一致（型が更新された後の内容＝再生成が要る）")
        block += 1
    if block == 0:
        print(f"  ✅ pass（出自 = 型 v{tpl.get('template_version')} に一致）")
    return block, False


def check_instance_health(target):
    """案件モード --lock: 生成 manifest 健全性（case 置換済・adopted 非空・na 理由非空）。"""
    print(f"\n{'='*70}\n■ 生成manifest健全性  [--lock]\n"
          f"  注: case 名が未置換〔〕でない・採用文書が宣言済・N/A 文書に理由がある\n{'-'*70}")
    inst, ihas, ierr = load_json_file(os.path.join(target, INSTANCE_MARKER), "生成 manifest")
    if not ihas or ierr:
        return 0  # 不在/parse 失敗は check_provenance が既に BLOCK/exit2 で扱う
    block = 0
    case = inst.get("case", "")
    if not (isinstance(case, str) and case.strip()):
        print("  ✗BLOCK case（案件名）が空")
        block += 1
    elif PLACEHOLDER_CHAR in case:
        print(f"  ✗BLOCK case に未置換プレースホルダ 〔 が残る: {case!r}（案件名を置換してから seal）")
        block += 1
    ad = inst.get("adopted_docs")
    if not (isinstance(ad, list) and ad):
        print("  ✗BLOCK adopted_docs（採用した番号文書）が空/配列でない")
        block += 1
    na = inst.get("na_docs", {})
    if isinstance(na, dict):
        for k, v in na.items():
            if not (isinstance(v, str) and v.strip()):
                print(f"  ✗BLOCK na_docs['{k}'] の N/A 理由が空（黙って外さない）")
                block += 1
    if block == 0:
        print(f"  ✅ pass（case={case!r}・adopted {len(ad)} 件・na 理由あり）")
    return block


def run_verify_receipt(target):
    """--verify-receipt（B5 consume 側・canonical 不要）: 合格証跡の doc ハッシュを現物と照合。
    一致=exit0 / 不一致・無し・壊れ=exit1。receipt が『この docs が型 vX でゲートを通った』の自己完結証明。"""
    data, has, err = load_json_file(os.path.join(target, RECEIPT), "合格証跡")
    if not has:
        print(f"⛔ 合格証跡 {RECEIPT} が無い（--verify-receipt は seal 済 doc に使う）", file=sys.stderr)
        return 1
    if err:
        print(f"⛔ 合格証跡 {RECEIPT} が壊れている（JSON parse error）", file=sys.stderr)
        return 1
    recorded = data.get("docs", {})
    docs = find_docs(target)
    doc_lines, unreadable = read_all_docs(docs)
    if unreadable:
        for d, e in unreadable:
            print(f"⛔ 文書が読めない [{os.path.basename(d)}]: {e}", file=sys.stderr)
        return 1
    now = {os.path.basename(d): hashlib.sha256("\n".join(doc_lines[d]).encode("utf-8")).hexdigest()
           for d in docs}
    mism = [k for k in sorted(set(recorded) | set(now)) if recorded.get(k) != now.get(k)]
    if mism:
        print(f"⛔ 合格証跡と現物 doc が不一致 {len(mism)} 件: {mism[:8]}"
              f"（seal 後に改竄/変更された＝再 seal が要る）", file=sys.stderr)
        return 1
    # inputs_hash（MAJ-11・在れば照合。旧形式 receipt は docs のみで後方互換）
    rec_inputs = data.get("inputs_hash")
    if rec_inputs is None:
        print("  ⚠ 旧形式 receipt（inputs_hash 無し）＝docs のみ照合（seal 入力の改竄は検知不能）")
    else:
        now_inputs = compute_inputs_hash(target)
        imism = [k for k in sorted(set(rec_inputs) | set(now_inputs))
                 if rec_inputs.get(k) != now_inputs.get(k)]
        if imism:
            print(f"⛔ seal 入力（manifest/config/台帳/checker）が receipt と不一致 {len(imism)} 件: {imism}"
                  f"（seal 後に入力を差し替え＝再 seal が要る）", file=sys.stderr)
            return 1
    print(f"✅ 合格証跡 検証 OK（{len(now)} 文書の sha256 + inputs_hash が receipt と一致・型 canonical 不要で consume）")
    return 0


def compute_inputs_hash(target):
    """seal の入力（出自 manifest/config/台帳/checker）の sha256（MAJ-11）。
    seal 後に入力を差し替えても同じ doc hash で有効に見える穴を塞ぐ。
    ※案件モードでは case dir に checker が無い（canonical 参照実行）＝checker 成分は null。"""
    return {
        INPUT_MANIFEST: _file_sha256(os.path.join(target, INPUT_MANIFEST)),
        CONFIG: _file_sha256(os.path.join(target, CONFIG)),
        LEDGER: _file_sha256(os.path.join(target, LEDGER)),
        "check_spec_doc.py": _file_sha256(os.path.join(target, "check_spec_doc.py")),
    }


def _receipt_body(data):
    """receipt の**内容本体**（sealed_at を除く全キー）。冪等判定の芯（時刻以外が同じなら再封印しない）。
    ここに sealed_at を残すと毎回不一致＝冪等が無効化するので、除外キーはこの 1 箇所だけで定義する。"""
    return {k: v for k, v in (data or {}).items() if k != "sealed_at"}


def write_receipt(target, doc_lines, template_provenance=None):
    """--lock PASS 時に合格証跡 receipt を出力（MAJ-07 部分 + MAJ-11 硬化）。
    案件モードでは型出自（version+manifest_hash）も凍結する（MAJ-04・B5 receipt 自己完結証明）。
    ★ MAJ-11: 戻り値 = 書込成功 bool。--lock 経路で False なら seal を通さない（証跡なし seal は穴）。
    receipt は docs だけでなく inputs_hash（manifest/config/台帳/checker）も凍結する。"""
    try:
        docs_hash = {
            os.path.basename(d): hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
            for d, lines in sorted(doc_lines.items())
        }
        receipt = {
            "gate_version": GATE_VERSION,
            "sealed_at": datetime.now().isoformat(timespec="seconds"),
            "docs": docs_hash,
            "inputs_hash": compute_inputs_hash(target),
            "_note": "合格証跡。将来の choke point 配線（証跡なしの handoff/LOCK 拒否）の evidence。"
                     "現状は出力のみ＝別経路の機械拒否は未配線（owner 保証範囲確定待ち）。"
                     "inputs_hash の checker 成分は案件モードで null（canonical 参照・型の repo の PR が守る射程）。",
        }
        if template_provenance:
            receipt["template_provenance"] = template_provenance
        # ★冪等（G6）: 中身（sealed_at 以外）が既存 receipt と同一なら **書かない**。
        #   理由: `--lock` を同じ中身で回し直す度に（人の手でも・検証の再走でも。昔は Stop hook と
        #   pre-commit の見張りが毎ターン回したが、どちらも今は無い） sealed_at だけが変わり、**tracked ファイルが毎ターン汚れる**＝その
        #   checkout が永久 dirty 化 → reaper（`_is_pristine`）が消せない隔離フォルダが積み上がる
        #   → 起動時の「未保存の変更」警告に**本物の未保存作業が埋もれる**。sealed_at は**どこからも
        #   読まれない**（`--verify-receipt` は docs / inputs_hash のみ照合）ゆえ据え置いても証跡は劣化しない。
        receipt_path = os.path.join(target, RECEIPT)
        prev, prev_has, prev_err = load_json_file(receipt_path, "合格証跡")
        if prev_has and not prev_err and _receipt_body(prev) == _receipt_body(receipt):
            print(f"  🧾 合格証跡 {RECEIPT} は既存と同一（再封印せず＝時刻だけの差分を作らない・冪等）")
            return True
        with open(receipt_path, "w", encoding="utf-8") as fh:
            json.dump(receipt, fh, ensure_ascii=False, indent=2)
        prov_note = ""
        if template_provenance:
            prov_note = f"・型出自 v{template_provenance.get('template_version')} 凍結"
        print(f"  🧾 合格証跡 {RECEIPT} を出力（{len(docs_hash)} 文書の sha256 + inputs_hash{prov_note}）")
        return True
    except Exception as e:
        print(f"  ✗BLOCK 合格証跡 {RECEIPT} の出力に失敗: {e}"
              f"（証跡なし seal は穴＝--lock で seal を通さない・MAJ-11）", file=sys.stderr)
        return False


def main():
    ap = argparse.ArgumentParser(add_help=True, description="設計書の型 universal fail-close ゲート")
    ap.add_argument("target", nargs="?", default=".", help="設計書ディレクトリ（既定 .）")
    ap.add_argument("--lock", action="store_true", help="LOCK 前関門（U4/U6/U7/U8 + 出自照合も強制）")
    ap.add_argument("--key", default=None, help="特定 check/finding だけ走らせる（前方一致・--lock 併用不可）")
    ap.add_argument("--stamp", action="store_true",
                    help="型モード専用: files/manifest_hash を再計算し template_version を bump（承認編集後）")
    ap.add_argument("--verify-receipt", dest="verify_receipt", action="store_true",
                    help="合格証跡と現物 doc の一致検証（canonical 型 不要・下流 consume・MAJ-04 B5）")
    ap.add_argument("--against", default=None,
                    help="案件モード --lock の出自照合先 型dir（既定=checker の在処 canonical）")
    ap.add_argument("--mode", choices=["template", "case"], default=None,
                    help="モード明示（CI 用・検出 identity と矛盾したら exit1）")
    args = ap.parse_args()

    target = args.target
    if not os.path.isdir(target):
        print(f"⛔ 対象ディレクトリが無い: {target}", file=sys.stderr)
        sys.exit(2)

    canonical_dir = os.path.realpath(os.path.dirname(os.path.abspath(__file__)))

    # ── --verify-receipt（canonical 不要の consume 側・独立モード）──
    if args.verify_receipt:
        sys.exit(run_verify_receipt(target))

    docs = find_docs(target)

    # fail-close ① 対象0件
    if not docs:
        print(f"⛔ 対象0件：設計書(NN_*.md)が {target} に無い。設計書/ を指すこと。", file=sys.stderr)
        sys.exit(2)

    # fail-close ②b 文書が読めない（握り潰さない・MAJ-06）
    doc_lines, unreadable = read_all_docs(docs)
    if unreadable:
        for d, e in unreadable:
            print(f"⛔ 文書が読めない [{os.path.basename(d)}]: {e}", file=sys.stderr)
        print(f"⛔ 未検査文書 {len(unreadable)}/{len(docs)} 件（権限/文字コード/I-O 異常）"
              f"→ fail-close 非0終了（黙って除外しない）", file=sys.stderr)
        sys.exit(2)

    # ── --stamp（型モード専用・承認済み型編集の後に身元を再刻印）──
    if args.stamp:
        sys.exit(run_stamp(target, docs, doc_lines))

    # ── 型/案件の身元モード自動判定（MAJ-04・曖昧は fail-close）──
    has_tpl = os.path.exists(os.path.join(target, TEMPLATE_MARKER))
    has_inst = os.path.exists(os.path.join(target, INSTANCE_MARKER))
    is_canonical = (os.path.realpath(target) == canonical_dir)
    global _POINT_ROOT_CAUSE
    _POINT_ROOT_CAUSE = not is_canonical and not (has_tpl and not has_inst)   # 設計書（案件）を照らす時だけ §3 を指す
    if is_canonical:
        mode = "template"                 # B1: canonical path 強制（marker 消しても型モード）
    elif has_tpl and has_inst:
        print(f"\n{'='*70}\n■ 身元 marker  [型/案件の境界]\n{'-'*70}")
        print(f"  ✗BLOCK {TEMPLATE_MARKER} と {INSTANCE_MARKER} が両方在る"
              f"＝型をコピーして変換せず埋めた『混ざり』状態（攻撃②）。"
              f"案件は checker/型marker を持たず canonical を参照実行する。")
        print(f"\n{'='*70}\n⛔ FAIL：型/案件が混線（両方 marker）→ 案件は {INSTANCE_MARKER} のみに揃える")
        sys.exit(1)
    elif has_tpl:
        mode = "template"
    elif has_inst:
        mode = "case"
    else:
        mode = "unmarked"                 # legacy コピー案件 or 未変換

    # --mode 明示は検出 identity と矛盾したら BLOCK（marker が真実源・fail-close）
    if args.mode and args.mode != mode:
        print(f"⛔ --mode『{args.mode}』が検出 identity『{mode}』と矛盾（marker が真実源）。"
              f"marker を正すか --mode を外す。", file=sys.stderr)
        sys.exit(1)

    # ── 型モード（型パッケージの純度）──
    if mode == "template":
        if args.lock:
            print(f"⛔ 型モード（{target}）に --lock は誤用: 型は 〔〕 を正当に含む＝案件 seal を通れない。"
                  f"型の完全性は --stamp で刻む。", file=sys.stderr)
            sys.exit(2)
        sys.exit(run_template_checks(target, docs, doc_lines))

    # 台帳（証跡）＋ 妥当性検証（MAJ-04）
    ledger_path = os.path.join(target, LEDGER)
    ledger_data, ledger_has, ledger_err = load_json_file(ledger_path, "証跡台帳")
    triaged_raw = list((ledger_data or {}).get("triaged", [])) if ledger_data else []
    if not ledger_has:
        print(f"（証跡台帳 {LEDGER} が無い → 証跡0件扱い。誤検知はここへ理由付きで ALLOW 記録すること）")
    elif ledger_err:
        print(f"（証跡台帳の parse に失敗 → 証跡0件扱い＝全ヒット BLOCK。台帳を直すこと）")
    triaged, malformed = validate_ledger(triaged_raw)

    # per-case config（semantic findings）＋ schema 検証（MAJ-05）
    config_path = os.path.join(target, CONFIG)
    config_data, config_has, config_err = load_json_file(config_path, "case config")
    # fail-close ② config が壊れている（JSON parse error）
    if config_has and config_err:
        print(f"⛔ per-case config {CONFIG} が壊れている（JSON parse error）。直してから再走。", file=sys.stderr)
        sys.exit(2)
    if config_has:
        cfg_errs = validate_config(config_data)
        if cfg_errs:
            print(f"⛔ per-case config {CONFIG} が schema 不整合（直してから再走）:", file=sys.stderr)
            for e in cfg_errs:
                print(f"    - {e}", file=sys.stderr)
            sys.exit(2)
    findings = list((config_data or {}).get("findings", [])) if config_data else []

    key = args.key

    # fail-close ②c 不明 key / --lock と --key 併用（部分実行 seal を封じる・MAJ-03）
    if key and args.lock:
        print("⛔ --lock（seal 関門）は全 check を走らせるため --key と併用不可"
              "（部分実行で seal しない）。--key は通常モードの単体診断専用。", file=sys.stderr)
        sys.exit(2)
    if key:
        known = known_targetable_keys(findings)
        if not any(str(kk).startswith(key) for kk in known if kk):
            print(f"⛔ 不明な key『{key}』：既知は {', '.join(k for k in known if k)}", file=sys.stderr)
            sys.exit(2)

    grand_block = 0
    consumed = set()      # 消費済み証跡 id（1証跡1ヒットの担保・MAJ-04）
    scanned_keys = []

    # ── 不正台帳エントリ＝証跡として無効＝BLOCK（MAJ-04）──
    if malformed:
        print(f"\n{'='*70}\n■ 台帳エントリ健全性  [証跡の強度]\n{'-'*70}")
        for t, why in malformed:
            ident = (t.get("check"), t.get("doc"), str(t.get("match", ""))[:24]) if isinstance(t, dict) else t
            print(f"  ✗BLOCK 不正な台帳エントリ（証跡無効・{why}） {ident}")
        print(f"  ⛔ {len(malformed)} 件（reason/by/date を埋め date=YYYY-MM-DD にする＝証跡は自己申告でなく記録）")
        grand_block += len(malformed)

    # ── universal 語彙検査 U1/U2/U3 ──
    for check, label, words, note in UNIVERSAL_WORD_CHECKS:
        if key and not check.startswith(key):
            continue
        scanned_keys.append(check)
        b, _ok = scan_pattern(check, label, words, note, doc_lines, docs, triaged, consumed, is_regex=False)
        grand_block += b

    # ── 構造検査 U5（常時）──
    if not key or "U5".startswith(key) or key.startswith("U5"):
        grand_block += check_traceability_blanks(doc_lines, docs)

    # ── semantic per-case findings ──
    for f in findings:
        fkey = f.get("key", "")
        if not fkey or (key and not fkey.startswith(key)):
            continue
        scanned_keys.append(fkey)
        note = f.get("note", "") + f"  | 正解: {f.get('正解','')}"
        pats = f.get("dead", [])
        if not pats:
            continue
        b, _ok = scan_pattern(fkey, "案件semantic", pats, note, doc_lines, docs, triaged, consumed, is_regex=True)
        grand_block += b

    if not findings and not key:
        print(f"\n（per-case config {CONFIG} が無い → semantic 意味検査はスキップ。"
              f"案件固有の『旧決定の言い換え残存』を機械で見たい時は config を author する）")

    # ── lock-mode 追加関門 U4/U6/U7/U8 ──（--key 併用は上で禁止済み＝全 check 走る）
    if args.lock:
        grand_block += check_propagation(doc_lines, docs)      # MAJ-08: DEC 伝播6項目・構造 parse
        grand_block += check_p0_core(target, docs)
        grand_block += check_traceability_exists(docs)          # MAJ-06: 17 対応表なし LOCK を塞ぐ
        grand_block += check_traceability_coverage(doc_lines, docs)  # MAJ-07: 02 Must ↔ 17 集合照合
        grand_block += check_ac_coverage(doc_lines, docs)      # MAJ-12: 全 BUS に AC ＋ 13 対応 AC 実在
        grand_block += check_premise_verification(doc_lines, docs)  # F2: 前提の依存度×不確実性＋high×high の S2下流ブロック明示
        grand_block += check_p0_structure(doc_lines, docs)
        grand_block += check_card_presence(target, doc_lines, docs)  # #6: 改修影響整合カード（改修時のみ・削除耐性）
        check_decision_match_section(doc_lines, docs)                # U9: 15 §6 決定照合（警告だけ・BLOCK に足さない）
        # ── 段2 中身の検査: 空集合ゆえに真になる照合を潰す ──
        grand_block += check_adopted_substance(target, doc_lines, docs)   # C1: 採用宣言と実体の一致
        grand_block += check_ac_substance(doc_lines, docs)                # C4b: AC の GWT 実体
        grand_block += check_acceptance_substance(doc_lines, docs)        # C2/C4: 13 の実体 + 02↔13↔17 双方向
        grand_block += check_stage_definition(doc_lines, docs)            # C3: 段階の実体と孤児段階
        m_block, m_exit2 = validate_manifest(target)
        if m_exit2:
            sys.exit(2)
        grand_block += m_block
        grand_block += check_supersedes_config(doc_lines, config_has, findings, config_data)
        # ── MAJ-04: 身元境界（案件モードは出自照合 + 生成 manifest 健全性 / 未マークは宣言必須）──
        if mode == "unmarked":
            print(f"\n{'='*70}\n■ 身元 marker  [型/案件の境界・--lock]\n{'-'*70}")
            print(f"  ✗BLOCK 未マーク案件は --lock 不可: gen_spec_case.py で {INSTANCE_MARKER}（生成 manifest）を"
                  f"宣言するか、legacy 案件は §使い方の backfill 手順で marker を付与せよ（escape flag は作らない=穴）")
            grand_block += 1
        elif mode == "case":
            against = args.against or canonical_dir
            p_block, p_exit2 = check_provenance(target, against)
            if p_exit2:
                sys.exit(2)
            grand_block += p_block
            grand_block += check_instance_health(target)

    # ── stale 証跡（台帳にあるが今回どの候補にも当たらない）＝WARN（非BLOCK）──
    scope = set(scanned_keys)
    if not key:
        stale = [t for t in triaged if id(t) not in consumed
                 and t.get("check") in scope]
    else:
        stale = [t for t in triaged if id(t) not in consumed
                 and t.get("check") in scope and str(t.get("check", "")).startswith(key)]
    if stale:
        print(f"\n{'-'*70}\n⚠ stale 証跡 {len(stale)} 件（対象行が消滅／内容変化で照合外れ。台帳掃除推奨・非BLOCK）")
        for t in stale:
            print(f"    - {t.get('check')} / {t.get('doc')} / match={str(t.get('match',''))[:30]!r}")

    # ── 機械化しないゲートの正直な告知（§4C・silent に全部やった顔をしない）──
    print(f"\n{'-'*70}\nℹ 本 gate は Gate4(例外耐性)/Gate6(環境・運用) を機械判定しない"
          f"＝文章判定ゆえ型ルールブックのチェックリスト（規律）で担保すること。"
          f"\nℹ Gate7(PoC進級) は high×high 前提の『S2 前提検証まで下流着手ブロック』明示だけ機械化"
          f"（前提検証ゲート F2・15 §5 ASM）＝どれが high×high か／PoC 失敗時の代替案網羅は文章判定で担保。"
          f"\nℹ Gate4 の『各主要フロー×7分類（入力/状態遷移/並行性/依存先/権限・攻撃/時間/運用・復旧）に"
          f"TEST-ID or N/A理由』の網羅 parse は未 gate（MAJ-03・重い＝17/13 の列存在まで機械化・フル gate は天井記帳）。"
          f"\nℹ U7 は P0核の『空/未記入』を落とすまで＝各 BUS の Given/When/Then 完全性・"
          f"要件ID対応の意味整合は規律 checklist で確認（過検知回避で非機械化）。")

    print(f"\n{'='*70}")
    mode_label = ("LOCK 関門" if args.lock else "通常") + f"・{mode}"
    if grand_block > 0:
        print(f"⛔ FAIL（{mode_label}）：BLOCK 合計 {grand_block} 件（対象 {len(docs)} 文書）"
              f"→ 誤検知だけは台帳へ ALLOW を理由付きで記録（違反の直し方は下の 直し: の行）")
        sys.exit(1)
    if args.lock:
        # 案件モード PASS 時は型出自（version+manifest_hash）を receipt に凍結（B5 自己完結証明）
        template_prov = None
        if mode == "case":
            inst, ih, ie = load_json_file(os.path.join(target, INSTANCE_MARKER), "生成 manifest")
            if ih and not ie:
                template_prov = inst.get("generated_from")
        if not write_receipt(target, doc_lines, template_prov):
            print(f"⛔ FAIL（{mode_label}）：合格証跡の書き込みに失敗＝seal を通さない"
                  f"（証跡なし seal は穴・MAJ-11 根治）", file=sys.stderr)
            sys.exit(1)
    print(f"✅ PASS（{mode_label}）：BLOCK 0（対象 {len(docs)} 文書・証跡照合済）")
    sys.exit(0)


# 設計書（案件）の赤（exit 1）で終わる時の最後の行（中身は細目 §3 が正本＝ここは指すだけ）。BLOCK を 1 行ずつ潰して再走させない。
# 型そのもの・合格証跡の照合（--verify-receipt）・brief の点検などは直す物が設計書でない＝指さない（main が案件と決めた時だけ立てる）
ROOT_CAUSE = ("直し: BLOCK の行を 1 つずつ潰して再走せず、意図（誰が作っても同じ物になる設計書を渡す）とのずれから入り、細目 §3「まず構造を疑う」で原因"
              "（要件の移し方・文書の組み方・型の使い方）から設計書を直す")
_POINT_ROOT_CAUSE = False


def run(argv=None) -> int:
    """main を回し、設計書の赤（exit 1）で終わる時だけ最後に ROOT_CAUSE を出す（案件のどの赤の口も 1 か所で指す）。"""
    global _POINT_ROOT_CAUSE
    _POINT_ROOT_CAUSE = False
    if argv is not None:
        sys.argv = [sys.argv[0]] + list(argv)
    try:
        main()
        code = 0
    except SystemExit as e:
        if isinstance(e.code, int) or e.code is None:
            code = e.code or 0
        else:                              # 文字列で終わった＝その文を落とさず出して exit 1
            print(e.code, file=sys.stderr)
            code = 1
    if code == 1 and _POINT_ROOT_CAUSE:
        sys.stderr.flush()
        print(ROOT_CAUSE, flush=True)
    return code


if __name__ == "__main__":
    sys.exit(run())
