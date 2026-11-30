"""窓の題の知らせ（plugin core の title.py・UserPromptSubmit）。

問題: 窓の見張り（session-watch）を畳んだ後、人が立てた窓の題に種類と状態の印が付かなくなった（決まりは細目 §4 にだけ在り、
知らせる口が無かった）。ここは作り物の会話の記録で、題が無い窓・前の返事の札と題の状態が食い違う窓に知らせが出て、
合っている窓・手の窓・クラウドでない窓には出ないことを、hooks.json の命令そのものを回して照らす。
知らせの言い回しは照らさず、題の付け替えの成功で止まるか（振る舞い）を見る。記録が読めない時は「読めない」と知らせる。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "core"
SET = "mcp__claude-code-remote__set_session_title"


def human(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def say(*texts):
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": t} for t in texts]}}


def tool(name, inp):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t", "name": name, "input": inp}]}}


def result():
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": "ok"}]}}


def run(tmp_path, log, remote="true"):
    p = tmp_path / "log.jsonl"
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in log), encoding="utf-8")
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    cmd = next(h["command"] for g in hooks["UserPromptSubmit"] for h in g["hooks"] if "/scripts/title.py" in h["command"])
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(PLUGIN), HOME=str(tmp_path), CLAUDE_CODE_REMOTE=remote)
    r = subprocess.run(["bash", "-c", cmd], input=json.dumps({"transcript_path": str(p), "prompt": "次"}),
                       capture_output=True, text=True, env=env, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.strip() else None


def titled(title, reply):
    return [human("直して"), tool(SET, {"session_id": "s", "title": title}), result(),
            say("見ます。"), tool("Bash", {"command": "ls"}), result(), say(reply), human("次")]


def failed():
    r = result()
    r["message"]["content"][0]["is_error"] = True
    return r


def test_題を付けていない窓には知らせが出て_付けるのに成功すると止まる(tmp_path):
    """振る舞いで見る: 知らせの文の言い回しでなく、題の付け替えの成功で知らせが止まる事（失敗では止まらない）。"""
    first = [human("親から: PR を見て")]
    assert run(tmp_path, first) is not None
    tried = first + [tool(SET, {"title": "🤖 レビュー: x"}), failed(), say("見ています。"), human("続けて")]
    assert run(tmp_path, tried) is not None                       # 失敗した付け替えでは止まらない
    done = first + [tool(SET, {"title": "🤖 レビュー: x"}), result(), say("見ています。"), human("続けて")]
    assert run(tmp_path, done) is None                            # 成功した付け替えで止まる


def test_付け替えの後に札が変われば知らせが戻り_同じ状態へ付け直すとまた止まる(tmp_path):
    base = [human("直して"), tool(SET, {"title": "🙋 題の直し"}), result(), say("✅終わった\n\n直しました。"), human("次")]
    assert run(tmp_path, base) is not None
    again = base + [tool(SET, {"title": "🙋✅ 題の直し"}), result(), say("✅終わった\n\n直しました。"), human("次の次")]
    assert run(tmp_path, again) is None


def unreadable_out(tmp_path, data):
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(PLUGIN), HOME=str(tmp_path), CLAUDE_CODE_REMOTE="true")
    r = subprocess.run(["python3", str(PLUGIN / "scripts" / "title.py")], input=json.dumps(data),
                       capture_output=True, text=True, env=env, timeout=30)
    assert r.returncode == 0, r.stderr                            # 読めなくても窓を止めない
    return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]


def untitled_out(tmp_path):
    return run(tmp_path, [human("x")])


@pytest.mark.parametrize("make", ["壊れた行だけ", "file が無い", "path が無い", "開けない"])
def test_読めない記録には_付けていない_でなく_読めない_と知らせる(tmp_path, make):
    """記録が読めない時に「まだ付けていない」と、確かめていない事を言わない（受入 1・作り物の読めない記録）。"""
    p = tmp_path / "bad.jsonl"
    if make == "壊れた行だけ":
        p.write_text("{壊れた\n[1, 2]\n", encoding="utf-8")
        data = {"transcript_path": str(p)}
    elif make == "file が無い":
        data = {"transcript_path": str(tmp_path / "無い.jsonl")}
    elif make == "path が無い":
        data = {}
    else:
        p.write_bytes(b"\xff\xfe\x00broken\n")
        data = {"transcript_path": str(p)}
    out = unreadable_out(tmp_path, data)
    assert out != untitled_out(tmp_path)
    sys.path.insert(0, str(PLUGIN / "scripts"))
    import title
    assert out.startswith(title.UNREADABLE.split("%s")[0]) and not out.startswith(title.UNTITLED[:40])


def test_壊れた行が混じるだけなら読めた行で照らす(tmp_path):
    p = tmp_path / "log.jsonl"
    rows = titled("🙋✅ 題の直し", "✅終わった\n\n直しました。")
    p.write_text("{壊れた\n" + "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    env = dict(os.environ, CLAUDE_CODE_REMOTE="true")
    r = subprocess.run(["python3", str(PLUGIN / "scripts" / "title.py")], input=json.dumps({"transcript_path": str(p)}),
                       capture_output=True, text=True, env=env, timeout=30)
    assert r.returncode == 0 and r.stdout.strip() == ""


def test_前の返事の札と題の状態が食い違えば付け替えるよう知らせる(tmp_path):
    out = run(tmp_path, titled("🙋 題の直し", "✅終わった\n\n直しました。"))
    assert out and "✅" in out and "🙋 題の直し" in out


def test_札と題の状態が合っていれば何も出さない(tmp_path):
    assert run(tmp_path, titled("🙋✅ 題の直し", "✅終わった\n\n直しました。")) is None
    assert run(tmp_path, titled("🤖💤 合流待ち", "💤待ち\n\nCI を待つ。")) is None


def test_失敗した付け替えを一覧に反映したと数えない(tmp_path):
    log = titled("🙋🛑 題の直し", "🛑止まった")[:-1]
    denied = result()
    denied["message"]["content"][0]["is_error"] = True
    log += [human("できた分を報告して"), tool(SET, {"title": "🙋✅ 題の直し"}),
            denied, say("✅終わった"), human("次")]
    out = run(tmp_path, log)
    assert out and "🙋🛑 題の直し" in out


def test_途中の実況でなく最後の道具の後の本文の札を見る(tmp_path):
    log = [human("直して"), tool(SET, {"title": "🙋❓ 題の直し"}), result(),
           say("❓答えて ではなく途中の文"), tool("Bash", {}), result(), say("❓答えて\n\nどちらにしますか"), human("A")]
    assert run(tmp_path, log) is None


def test_手の窓と札の無い一言の返事とクラウドでない窓は照らさない(tmp_path):
    assert run(tmp_path, titled("✋ 鍵を入れる", "✅終わった")) is None
    assert run(tmp_path, titled("🙋 題の直し", "はい、そうです。")) is None
    assert run(tmp_path, [human("x")], remote="") is None


def test_読めない知らせは窓ごとに1回で止み_読めた後にまた読めなくなれば1回戻る(tmp_path):
    """受け入れ: 記録が読めない窓で、最初の頼みに知らせ、後の頼みでは出さない（同じ訳を毎回繰り返さない）。
    記録が読めた頼みを挟めば、また読めなくなった時に 1 回知らせる。別の窓には別に 1 回知らせる。"""
    bad = {"transcript_path": str(tmp_path / "無い.jsonl"), "session_id": "session_abc"}
    first = unreadable_out(tmp_path, bad)
    assert first and "確かめられない" in first
    for _ in range(2):
        assert silent_out(tmp_path, bad)                          # 2 回目・3 回目は出さない
    assert unreadable_out(tmp_path, dict(bad, session_id="session_other"))   # 別の窓は別に 1 回
    good = tmp_path / "good.jsonl"
    good.write_text(json.dumps(human("x")) + "\n", encoding="utf-8")
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(PLUGIN), HOME=str(tmp_path), CLAUDE_CODE_REMOTE="true")
    subprocess.run(["python3", str(PLUGIN / "scripts" / "title.py")], check=True, capture_output=True, env=env,
                   input=json.dumps({"transcript_path": str(good), "session_id": "session_abc"}), text=True)
    assert unreadable_out(tmp_path, bad)                          # 読めた後にまた読めない → 1 回戻る


def silent_out(tmp_path, data):
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(PLUGIN), HOME=str(tmp_path), CLAUDE_CODE_REMOTE="true")
    r = subprocess.run(["python3", str(PLUGIN / "scripts" / "title.py")], input=json.dumps(data),
                       capture_output=True, text=True, env=env, timeout=30)
    return r.returncode == 0 and not r.stdout.strip()
