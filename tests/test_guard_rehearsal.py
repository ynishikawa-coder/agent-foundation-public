"""守りの hook の rehearsal が、本番の前の書かない試しの旗を回す手・足す手を止め、外の道具の旗と文書は通すか。

意図: 確かめを本番の実のデータで行う形（核 §3・細目 §3「本番で確かめる」）を、試しの旗を回す・足す入口で守る。
課題: 書かない試しの旗で回した結果を「確かめた」と報告し、本番の誤りが残った。
原因: 試しの旗を持つ道具とそれを回す手順が在り、試しが確かめの代わりに使えた。
"""
import pytest

from test_guard import denied, env  # noqa: F401  （fixture）

DRY = "--dry" + "-run"            # この file 自身が旗の定義の形を持たないよう、実行時に組む
TRY = "--試し" + "に書かない"


def bash(cmd):
    return {"tool_name": "Bash", "session_id": "s1", "tool_input": {"command": cmd}}


def write(path, content):
    return {"tool_name": "Write", "session_id": "s1", "tool_input": {"file_path": path, "content": content}}


@pytest.mark.parametrize("cmd", [
    f"python3 tools/run.py {DRY}",
    f"cd x && python3 -B scripts/calc.py --month 2026-11 {TRY}",
    f"./run.sh {DRY}",
    f"node bin/send.mjs --no-write",
    f"uv run tools/run.py {DRY}=1",
])
def test_repo_の_script_を試しの旗で回す手を止める(env, cmd):
    assert denied(env, bash(cmd))


@pytest.mark.parametrize("cmd", [
    f"git push {DRY} origin main",
    f"npm publish {DRY}",
    "python3 tools/run.py --month 2026-11",
    f"grep -rn -- '{DRY}' .",
])
def test_外の道具の旗と旗無しの本番は通す(env, cmd):
    assert not denied(env, bash(cmd))


@pytest.mark.parametrize("path,content", [
    ("tools/run.py", f'ap.add_argument("{DRY}", action="store_true")\n'),
    ("tools/run.py", f'ap.add_argument("-n", "{TRY}", action="store_true")\n'),
    ("bin/send.js", f"program.option('{DRY}', 'no write')\n"),
    ("run.sh", f'case "$1" in\n  {DRY}) DRY=1 ;;\nesac\n'),
])
def test_道具に試しの旗を足す手を止める(env, path, content):
    assert denied(env, write(path, content))


@pytest.mark.parametrize("path,content", [
    ("docs/手順.md", f'ap.add_argument("{DRY}")\n'),
    ("tools/run.py", 'ap.add_argument("--month", required=True)\n'),
    ("tools/push.py", f'subprocess.run(["git", "push", "{DRY}"])\n'),
])
def test_文書と本番の旗と外の道具の呼び出しは通す(env, path, content):
    assert not denied(env, write(path, content))
