#!/usr/bin/env python3
"""起こす道の無い 💤 の知らせ（plugin core・UserPromptSubmit の hook・止めない）。

意図: `💤待ち` で締めた窓は、待つ相手の返事か自分で置いた時刻で必ず起きて続きをやる（細目 §5「4 札の中身」）。
課題: 返事を 💤 で締めたのに、窓を起こす道（子の窓・send_message・send_later・予定の作業・PR の見張り・裏で走る作業など）を
  一度も置いておらず、オーナーが次に何か打つまで誰もその窓を起こさなかった（待っているつもりで止まっていた）。
原因: 💤 の決まり（来たら AI が自分で続ける）を細目の文にだけ置き、締めた返事と起こす道の有無を照らす口が無かった。
  使う側（別の repo）は自分の Stop の hook で照らしていたが、土台は返事を止めずに知らせると決めた（Stop の hook を使わない）ので、
  同じ点検が土台に無かった。
形: 頼みが来た時に会話の記録（hook 入力の transcript_path）を読み、前の返事の 1 行目の札（読み方の正本は title.py の read と CARD）が
  💤 で、この窓でそれまでに起こす道を一度も置いていなければ、AI に知らせる（止めない）。起こす道は
  - 窓を起こす道具の呼び出し（WAIT_OPS・MCP の道具は server の名を外した道具の名で見る）
  - 実際に裏で走った道具（道具に書いた値でなく道具の結果で見る: Agent は async_launched・Bash は backgroundTaskId）
  前の返事が 💤 でない・記録が無い・読めない・hook が壊れた時は何も出さない（窓を止めない）。読むのは会話の記録だけ。
"""
from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import title  # noqa: E402  返事の札の読み方と記録の行の読み方の正本（写さない）

WAIT = "💤"
# 窓を起こす道具（返事・知らせ・時刻で、この窓に次の番が来る）
WAIT_OPS = frozenset({"create_session", "send_message", "send_later", "create_trigger", "fire_trigger", "watch_url",
                      "subscribe_pr_activity", "ScheduleWakeup", "CronCreate", "Monitor", "Workflow", "SendMessage"})
MCP = re.compile(r"^mcp__.+?__(.+)$")
NOTE = ("[core] 前の返事を「💤待ち」で締めたが、この窓にはそれまでに窓を起こす道（子の窓・send_message・send_later・"
        "予定の作業・PR の見張り・裏で走る作業など）が一つも無かった＝今の頼みが来るまで誰もこの窓を起こさなかった。"
        "待つなら、待つ相手から返事が届く道を置いてから 💤 で締める（例: send_later で日本時間の時刻に起こす）。"
        "オーナーの答えを待つなら ❓、待たずに済むなら 💤 以外で締める（細目 §5「4 札の中身」・止めずに知らせるだけ）。")


def op_of(name: str) -> str:
    m = MCP.match(name or "")
    return m.group(1) if m else (name or "")


def _ran_in_background(row: dict) -> bool:
    res = row.get("toolUseResult")
    return isinstance(res, dict) and (res.get("isAsync") is True or res.get("status") == "async_launched"
                                      or bool(res.get("backgroundTaskId")))


def ever_waited(path: str) -> bool:
    """この窓で、窓を起こす道を一度でも置いたか。"""
    for row in title.rows(path):
        if row.get("type") == "assistant":
            if any(isinstance(b, dict) and b.get("type") == "tool_use" and op_of(str(b.get("name") or "")) in WAIT_OPS
                   for b in title.blocks(row)):
                return True
        elif row.get("type") == "user" and _ran_in_background(row):
            return True
    return False


def note(data: dict) -> str | None:
    path = data.get("transcript_path")
    if not path or not os.path.isfile(path):
        return None
    try:
        _, card = title.read(path)
        if card != WAIT or ever_waited(path):
            return None
    except title.Unreadable:
        return None
    return NOTE


def main() -> int:
    try:
        data = json.loads(sys.stdin.read() or "{}")
        text = note(data) if isinstance(data, dict) else None
    except Exception:
        return 0   # 壊れても窓を止めない
    if text:
        out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}
        sys.stdout.write(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
