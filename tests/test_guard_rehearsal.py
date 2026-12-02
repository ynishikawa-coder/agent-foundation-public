"""守りの hook の rehearsal が、本番の前の書かない試しの旗を回した手・足した手を知らせ（1 段目＝止めない）、外の道具の旗・
引用符や heredoc の中の語・文書は黙って通すか。

意図: 確かめを本番の実のデータで行う形（核 §3・細目 §3「本番で確かめる」）を、試しの旗を回す・足す入口で守る。
課題: 書かない試しの旗で回した結果を「確かめた」と報告し、本番の誤りが残った。
原因: 試しの旗を持つ道具とそれを回す手順が在り、試しが確かめの代わりに使えた。
"""
import pytest

from test_guard import denied, env, hook  # noqa: F401  （fixture）


def told(env, payload):
    """知らせた（PostToolUse の隣の文に rehearsal の文が在る）か。1 段目なので pre では止めない事も同時に見る。"""
    assert not denied(env, payload)
    return "書かない試し" in hook(env, "post", payload).get("additionalContext", "")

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
    f"npx tsx scripts/send.ts {DRY}",
    f"/home/u/repo/tools/run.py {DRY}",
])
def test_repo_の_script_を試しの旗で回した手を知らせる(env, cmd):
    assert told(env, bash(cmd))


@pytest.mark.parametrize("cmd", [
    f"git push {DRY} origin main",
    f"npm publish {DRY}",
    "python3 tools/run.py --month 2026-11",
    f"grep -rn -- '{DRY}' .",
    f"/usr/bin/git push {DRY} origin main",
    f"/usr/local/bin/kubectl apply {DRY}=client -f x.yaml",
    f'git commit -m "道具を直した; ./run.sh {DRY} を消した"',
    f"git commit -F - <<'EOF'\n直した\n./run.sh {DRY} | 消した\nEOF",
    f"echo 'python3 tools/run.py {DRY}' > note.txt",
])
def test_外の道具の旗と引用符の中と旗無しの本番は通す(env, cmd):
    assert not told(env, bash(cmd))


@pytest.mark.parametrize("path,content", [
    ("tools/run.py", f'ap.add_argument("{DRY}", action="store_true")\n'),
    ("tools/run.py", f'ap.add_argument("-n", "{TRY}", action="store_true")\n'),
    ("bin/send.js", f"program.option('{DRY}', 'no write')\n"),
    ("run.sh", f'case "$1" in\n  {DRY}) DRY=1 ;;\nesac\n'),
])
def test_道具に試しの旗を足した手を知らせる(env, path, content):
    assert told(env, write(path, content))


@pytest.mark.parametrize("path,content", [
    ("docs/手順.md", f'ap.add_argument("{DRY}")\n'),
    ("tools/run.py", 'ap.add_argument("--month", required=True)\n'),
    ("tools/push.py", f'subprocess.run(["git", "push", "{DRY}"])\n'),
])
def test_文書と本番の旗と外の道具の呼び出しは通す(env, path, content):
    assert not told(env, write(path, content))


# 旗の見分け方は 2 か所（見張りの命令の読み・古い形の一覧の行 trial-flag）に在る。行は 1 本の正規表現で使う側の file を
# 照らすので、同じ命令の並びに両方を当て、ずれ（外の道具の旗に当たる・repo の script を見落とす）を落とす。
import importlib.util  # noqa: E402
from pathlib import Path  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, _ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_rehearsal = _load("rehearsal_for_olds", "plugins/guard/scripts/rehearsal.py")
_kaku = _load("kaku_for_olds", "plugins/core/scripts/kaku.py")
_ROW = next(r for r in _kaku.olds_table() if r["id"] == "trial-flag")


@pytest.mark.parametrize("cmd,hit", [
    (f"./tools/x.py {DRY}", True),
    (f"python3 tools/run.py {DRY}", True),
    (f"cd tools && python3 run.py {DRY}", True),
    (f"TZ=Asia/Tokyo uv run tools/run.py {TRY}", True),
    (f"kubectl apply -f ./k8s {DRY}=client", False),
    (f"helm upgrade app ./chart {DRY}", False),
    (f"rsync -av ./dist/ host:/srv {DRY}", False),
    (f"cd ./web && npm publish {DRY}", False),
    (f"./build.sh && npm publish {DRY}", False),
    (f"python3 -m pip install . {DRY}", False),
    ("python3 tools/run.py --month 2026-11", False),
    (f"python3 tools/run.py \\\n  {DRY}", True),
    ("./tools/x.py " + DRY.upper(), True),
    (f"./tools/x.py\necho {DRY}", False),
])
def test_古い形の行と見張りは同じ命令に同じ答え(cmd, hit):
    assert bool(_rehearsal.check_bash(cmd)) is hit
    for rel in ("docs/手順.md", "run.sh"):
        text = f"```sh\n{cmd}\n```\n" if rel.endswith(".md") else cmd + "\n"
        assert _kaku.old_hit(_ROW, rel, text) is hit, (rel, cmd)


@pytest.mark.parametrize("rel,text,hit", [
    ("tools/a.py", f'ap.add_argument(\n    "{DRY}", action="store_true")\n', True),
    ("tools/a.py", f'ap.add_argument("-n", "{DRY}")\n', True),
    ("tools/a.js", f'program.option("{DRY}")\n', True),
    ("tools/x.sh", f'case "$1" in\n  -n|{DRY}) N=1;;\nesac\n', True),
    ("tools/a.py", 'ap.add_argument("--month")\n', False),
    ("tools/a.py", f'subprocess.run(["git", "push", "{DRY}"])\n', False),
])
def test_古い形の行と見張りは同じ旗の定義に同じ答え(rel, text, hit):
    assert bool(_rehearsal.DEF_RE.search(text)) is hit
    assert _kaku.old_hit(_ROW, rel, text) is hit, (rel, text)


@pytest.mark.parametrize("text,hit", [
    (f"    - run: python scripts/x.py {DRY}\n", True),
    (f"      run: ./x.sh {DRY}\n", True),
    (f"      run: kubectl apply -f k8s {DRY}\n", False),
])
def test_古い形の行は_ci_の_run_の命令も名指す(text, hit):
    assert _kaku.old_hit(_ROW, ".github/workflows/ci.yml", text) is hit
