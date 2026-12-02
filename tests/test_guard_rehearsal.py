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


# 形の定義は古い形の一覧の行 trial-flag 1 つで、見張りはその行を読む。見張りが知らせる物は行が使う側で名指す物の中に
# 在る（見張り ⊆ 行）事と、行が名指す回す手を見張りも知らせる事を、同じ並びに両方を当てて見る。
import importlib.util  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, _ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sys.path.insert(0, str(_ROOT / "plugins" / "guard" / "scripts"))
_rehearsal = _load("rehearsal_for_olds", "plugins/guard/scripts/rehearsal.py")
_kaku = _load("kaku_for_olds", "plugins/core/scripts/kaku.py")
_ROW = next(r for r in _kaku.olds_table() if r["id"] == "trial-flag")


def test_見張りは古い形の行をそのまま読む():
    kaku, row = _rehearsal.row()
    assert row["id"] == "trial-flag" and row["re"].pattern == _ROW["re"].pattern
    for name in ("FLAG", "FLAG_RE", "DEF_RE", "CODE_EXT"):
        assert not hasattr(_rehearsal, name), name   # 形を見張りに写さない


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
    (f"(./tools/x.py {DRY})", True),
    (f"out=$(./tools/x.py {DRY})", True),
    (f"./gradlew build {DRY}", True),
    (f"node_modules/.bin/tsc {DRY}", False),
    (f"bash scripts/deploy.bash {DRY}", True),
])
def test_古い形の行と見張りは同じ命令に同じ答え(cmd, hit):
    assert bool(_rehearsal.check_bash(cmd)) is hit
    for rel in ("docs/手順.md", "run.sh"):
        text = f"```sh\n{cmd}\n```\n" if rel.endswith(".md") else cmd + "\n"
        assert _kaku.old_hit(_ROW, rel, text) is hit, (rel, cmd)


@pytest.mark.parametrize("cmd", [
    f'git commit -m "道具を直した; ./run.sh {DRY} を消した"',
    f"git commit -F - <<'EOF'\n直した\n./run.sh {DRY} | 消した\nEOF",
    f"echo 'python3 tools/run.py {DRY}' > note.txt",
])
def test_見張りは引用符と_heredoc_の中を回す手と読まない(cmd):
    assert not _rehearsal.check_bash(cmd)


@pytest.mark.parametrize("rel,text,hit", [
    ("tools/a.py", f'ap.add_argument(\n    "{DRY}", action="store_true")\n', True),
    ("tools/a.py", f'ap.add_argument("-n", "{DRY}")\n', True),
    ("tools/a.js", f'program.option("{DRY}")\n', True),
    ("tools/a.tsx", f'program.option("{DRY}")\n', True),
    ("tools/x.sh", f'case "$1" in\n  -n|{DRY}) N=1;;\nesac\n', True),
    ("tools/x.bash", f'case "$1" in\n  {DRY}) N=1;;\nesac\n', True),
    ("tools/a.py", 'ap.add_argument("--month")\n', False),
    ("tools/a.py", f'subprocess.run(["git", "push", "{DRY}"])\n', False),
    ("docs/手順.md", f'ap.add_argument("{DRY}")\n', False),
])
def test_古い形の行と見張りは同じ書いた_file_に同じ答え(rel, text, hit):
    assert bool(_rehearsal.check_write(rel, text)) is hit, (rel, text)
    assert _kaku.old_hit(_ROW, rel, text) is hit, (rel, text)


@pytest.mark.parametrize("rel,text", [
    ("tests/test_a.py", f'ap.add_argument("{DRY}")\n'),
    ("CHANGELOG.md", f"```sh\n./run.sh {DRY}\n```\n"),
    ("notes.txt", f"./run.sh {DRY}\n"),
    ("/tmp/x/tools/plugins/core/古い形.json", f'"./run.sh {DRY}"\n'),
])
def test_見張りは行の_files_の外へ書いた物を知らせない(rel, text):
    assert not _rehearsal.check_write(rel, text)


@pytest.mark.parametrize("text,hit", [
    (f"    - run: python scripts/x.py {DRY}\n", True),
    (f"      run: ./x.sh {DRY}\n", True),
    (f"      run: kubectl apply -f k8s {DRY}\n", False),
])
def test_古い形の行は_ci_の_run_の命令も名指す(text, hit):
    assert _kaku.old_hit(_ROW, ".github/workflows/ci.yml", text) is hit
    assert bool(_rehearsal.check_write(".github/workflows/ci.yml", text)) is hit


def _edit_in_repo(tmp_path, rel, before, old, new):
    """git の作業の木に before の file を置き、Edit（old→new）を当てた後の disk で見張りの知らせを返す。"""
    (tmp_path / ".git").mkdir(exist_ok=True)
    f = tmp_path / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(before.replace(old, new, 1), encoding="utf-8")
    ti = {"file_path": str(f), "old_string": old, "new_string": new}
    return _rehearsal.notice({"tool_name": "Edit", "tool_input": ti}, {}), f


@pytest.mark.parametrize("rel,before,old,new", [
    ("tools/x.sh", "echo a\n# TODO\n", "TODO", f"./run.sh {DRY}"),
    ("tools/a.py", '"""道具。\n\n説明\n"""\nimport sys\n', "説明", f"Usage:\n  ./run.py {DRY}"),
    ("tools/a.py", '"""道具。\n\n説明\n"""\nimport sys\n', "説明", f'ap.add_argument("{DRY}")'),
    ("tools/a.js", "/*\n説明\n*/\nconst a = 1;\n", "説明", f"program.option('{DRY}')"),
])
def test_見張りは_edit_を書いた後の_file_で読み_注釈の中は知らせない(tmp_path, rel, before, old, new):
    told_text, f = _edit_in_repo(tmp_path, rel, before, old, new)
    assert not told_text
    assert _kaku.old_hit(_ROW, rel, f.read_text(encoding="utf-8")) is False


@pytest.mark.parametrize("rel,before,old,new", [
    ("tools/a.py", "import argparse\nap = argparse.ArgumentParser()\nX = 1\n", "X = 1", f'ap.add_argument("{DRY}")'),
    ("tools/x.sh", "echo a\nTODO\n", "TODO", f"./run.sh {DRY}"),
])
def test_見張りは_edit_で足した回す手と旗の定義を知らせる(tmp_path, rel, before, old, new):
    told_text, f = _edit_in_repo(tmp_path, rel, before, old, new)
    assert told_text
    assert _kaku.old_hit(_ROW, rel, f.read_text(encoding="utf-8")) is True


def test_見張りは前から在る旗を_edit_のたびに知らせない(tmp_path):
    before = f'import argparse\nap = argparse.ArgumentParser()\nap.add_argument("{DRY}")\nX = 1\n'
    told_text, _ = _edit_in_repo(tmp_path, "tools/a.py", before, "X = 1", "X = 2")
    assert not told_text


def test_見張りは_git_の木の外の_file_を知らせない(tmp_path):
    f = tmp_path / "tests" / "run.py"
    f.parent.mkdir()
    f.write_text(f'ap.add_argument("{DRY}")\n', encoding="utf-8")
    ti = {"file_path": str(f), "content": f.read_text(encoding="utf-8")}
    assert not _rehearsal.notice({"tool_name": "Write", "tool_input": ti}, {})
    (tmp_path / "tools").mkdir()
    g = tmp_path / "tools" / "run.py"
    g.write_text(ti["content"], encoding="utf-8")
    assert not _rehearsal.notice({"tool_name": "Write", "tool_input": {"file_path": str(g), "content": ti["content"]}}, {})
