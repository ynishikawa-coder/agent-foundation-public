"""起こす道の無い 💤 の知らせ（plugin core の wait_watch.py・UserPromptSubmit）。

意図: 💤 で締めた窓が、起こす道を置かないまま止まっている事を、次の頼みの時に AI へ知らせる（止めない）。
課題: 💤 で締めたのに窓を起こす道を一度も置かず、オーナーが次に打つまで誰も起こさない窓が出ていた。
原因: 💤 の決まりを細目の文にだけ置き、締めた返事と起こす道の有無を照らす口が土台に無かった。
ここは hooks.json の命令そのものを回し、💤 で締めて起こす道が無い時だけ知らせが出て、起こす道（窓を起こす道具・
実際に裏で走った道具）が在る時・💤 でない時・記録が無い時は出ないことを照らす。知らせの言い回しは照らさない。
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "core"


def human(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def say(text):
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}


def tool(name, inp, tid="t"):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def result(tid="t", res=None):
    row = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": "ok"}]}}
    if res is not None:
        row["toolUseResult"] = res
    return row


def run(tmp_path, log=None, data=None):
    if data is None:
        p = tmp_path / "log.jsonl"
        p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in log), encoding="utf-8")
        data = {"transcript_path": str(p), "prompt": "次"}
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    cmd = next(h["command"] for g in hooks["UserPromptSubmit"] for h in g["hooks"]
               if "/scripts/wait_watch.py" in h["command"])
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(PLUGIN), HOME=str(tmp_path))
    r = subprocess.run(["bash", "-c", cmd], input=json.dumps(data), capture_output=True, text=True, env=env, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.strip() else None


WAITING = "💤待ち\nCI の結果を待つ。\nAI がこの後やること: CI を見る\nあなたがやること: なし"


def test_起こす道の無い待ちを知らせる(tmp_path):
    log = [human("直して"), tool("Bash", {"command": "ls"}), result(), say(WAITING), human("次")]
    assert run(tmp_path, log)


@pytest.mark.parametrize("name", ["mcp__claude-code-remote__send_later", "mcp__any-server__subscribe_pr_activity",
                                  "ScheduleWakeup", "Monitor", "mcp__claude-code-remote__create_session"])
def test_起こす道具を置いた窓には出さない(tmp_path, name):
    log = [human("直して"), tool(name, {}), result(), say(WAITING), human("次")]
    assert run(tmp_path, log) is None


def test_前の番で置いた起こす道も数える(tmp_path):
    log = [human("見張って"), tool("mcp__claude-code-remote__subscribe_pr_activity", {}), result(), say("✅終わった"),
           human("次は"), say(WAITING), human("次")]
    assert run(tmp_path, log) is None


@pytest.mark.parametrize("res", [{"status": "async_launched"}, {"backgroundTaskId": "b1"}, {"isAsync": True}])
def test_実際に裏で走った道具は起こす道に数える(tmp_path, res):
    log = [human("直して"), tool("Agent", {}), result(res=res), say(WAITING), human("次")]
    assert run(tmp_path, log) is None


def test_道具に裏で走らせると書いただけでは数えない(tmp_path):
    log = [human("直して"), tool("Bash", {"command": "ls", "run_in_background": True}), result(res={"stdout": ""}),
           say(WAITING), human("次")]
    assert run(tmp_path, log)


@pytest.mark.parametrize("reply", ["✅終わった\n済んだ。", "❓答えて\nどちらにしますか。", "了解です。", "途中で 💤待ち と書いた"])
def test_待ちで締めていなければ出さない(tmp_path, reply):
    log = [human("直して"), say(reply), human("次")]
    assert run(tmp_path, log) is None


def test_記録が無い_読めない時は黙って通す(tmp_path):
    assert run(tmp_path, data={"prompt": "次"}) is None
    assert run(tmp_path, data={"transcript_path": str(tmp_path / "無い.jsonl")}) is None
    bad = tmp_path / "bad.jsonl"
    bad.write_text("これは JSON でない\n", encoding="utf-8")
    assert run(tmp_path, data={"transcript_path": str(bad)}) is None


def test_壊れた入力でも窓を止めない(tmp_path):
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    cmd = next(h["command"] for g in hooks["UserPromptSubmit"] for h in g["hooks"]
               if "/scripts/wait_watch.py" in h["command"])
    r = subprocess.run(["bash", "-c", cmd], input="{壊れ", capture_output=True, text=True, timeout=30,
                       env=dict(os.environ, CLAUDE_PLUGIN_ROOT=str(PLUGIN), HOME=str(tmp_path)))
    assert r.returncode == 0 and r.stdout == ""
