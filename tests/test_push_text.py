"""push の前に、送る中身の秘密・顧客の語を照らす見張り（push_text）。

見張る壊れ:
- 秘密・顧客の語が入った commit が、そのまま push される。
- 照らせない（束が無い・壊れた・git が落ちた）のに通す。止めの文に語や鍵を写す。
- 設定の無い窓で hook を置く・何かを止める。
- repo 自身の hook が走らなくなる。hook を飛ばす打ち方が通る。
hook は本物の guard.py と、置かれた pre-push の file を通して回す。語・鍵は作り物。
"""
import os
import subprocess

import pytest

from test_guard import bash, env, hook  # noqa: F401  （env は fixture）
from test_public_guard import _bundle_of

WORD = "見本商事"
KEY = "ghp_" + "a1B2" * 9
URL = "https://example.invalid/o/r.git"
ZERO = "0" * 40


def git(env, repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture
def win(env, tmp_path):
    """照らしを点けた窓（HOME も一時の置き場）。"""
    home = tmp_path / "home"
    home.mkdir()
    for k in [k for k in env if k.startswith("GIT_") or k == "XDG_CONFIG_HOME"]:
        del env[k]
    env.update(HOME=str(home), CLAUDE_CONFIG_DIR=str(tmp_path / "userconf"), AF_PUSH_GUARD_BUNDLE_ENV="MY_TERMS",
               MY_TERMS=_bundle_of([WORD]), GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
    return env


@pytest.fixture
def repo(win, tmp_path):
    r = tmp_path / "proj"
    commit(win, r, "a.txt", "はじめ\n", "はじめ")
    return r


def commit(env, repo, name, body, msg="足す"):
    (repo / name).write_bytes(body.encode("utf-8"))
    git(env, repo, "add", "-A")
    git(env, repo, "commit", "-q", "-m", msg)


def start(env):
    return hook(env, "start", {"hook_event_name": "SessionStart", "source": "startup"})


def hooks_dir(env):
    return os.path.join(env["HOME"], ".config", "agent-foundation", "git-hooks")


def push(env, repo, branch="topic", url=URL, sha=None, remote="origin"):
    """置かれた pre-push を、git と同じ引数・標準入力で呼ぶ。"""
    sha = sha or git(env, repo, "rev-parse", "HEAD")
    return subprocess.run([os.path.join(hooks_dir(env), "pre-push"), remote, url], cwd=repo, env=env,
                          input="refs/heads/x %s refs/heads/%s %s\n" % (sha, branch, ZERO), capture_output=True, text=True)


def why(env, payload):
    out = hook(env, "pre", payload)
    return out.get("permissionDecisionReason", "") if out.get("permissionDecision") == "deny" else ""


def test_当たりの無い_push_は通す(win, repo):
    start(win)
    r = push(win, repo)
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("name, body, msg", [
    ("b.txt", "1 行目\n%s 御中\n" % WORD, "足す"),
    ("b.txt", "token = %s\n" % KEY, "足す"),
    ("b.txt", "空\n", "%s の分" % WORD),
    ("%s.txt" % WORD, "空\n", "足す"),
    ("%s.txt" % WORD, "", "足す"),
    ("b.bin", "\0\n%s\n" % KEY, "足す"),
    ("b.txt", "x\r%s\rz\n" % KEY, "足す"),
    ("b.txt", "x\r%s\rz\n" % WORD, "足す"),
])
def test_秘密か顧客の語が入った_commit_は止め_語と鍵を文に写さない(win, repo, name, body, msg):
    start(win)
    commit(win, repo, name, body, msg)
    r = push(win, repo)
    assert r.returncode == 1
    assert "外へ出せない物がある" in r.stderr
    assert WORD not in r.stderr and KEY not in r.stderr


def test_足した後に消した_commit_も止める(win, repo):
    """壊れ: 先端だけを見て、履歴に残る中身を見ない。"""
    start(win)
    commit(win, repo, "b.txt", WORD + "\n")
    commit(win, repo, "b.txt", "消した\n")
    assert push(win, repo).returncode == 1


def test_中身の変わらない改名でも名を照らす(win, repo):
    start(win)
    git(win, repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(win, repo, "mv", "a.txt", WORD + ".txt")
    git(win, repo, "commit", "-q", "-m", "改名")
    assert push(win, repo).returncode == 1


def test_顧客の語の名の_file_を消す_push_は通す(win, repo):
    """壊れ: 直す為の削除まで止める。"""
    commit(win, repo, WORD + ".txt", "空\n")
    git(win, repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    start(win)
    git(win, repo, "rm", "-q", WORD + ".txt")
    git(win, repo, "commit", "-q", "-m", "消す")
    r = push(win, repo)
    assert r.returncode == 0, r.stderr


def test_枝の名の顧客の語を止め_もう_remote_に在る_commit_は照らさない(win, repo):
    start(win)
    commit(win, repo, "b.txt", WORD + "\n")
    git(win, repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert push(win, repo).returncode == 0
    assert push(win, repo, branch=WORD).returncode == 1


def test_枝を消す_push_と手元の_path_への_push_は照らさない(win, repo, tmp_path):
    start(win)
    commit(win, repo, "b.txt", WORD + "\n")
    assert push(win, repo, sha=ZERO).returncode == 0
    assert push(win, repo, url=str(tmp_path)).returncode == 0


@pytest.mark.parametrize("terms", ["", "壊れた束"])
def test_束を読めない時は止め_値を写さない(win, repo, terms):
    start(win)
    win["MY_TERMS"] = terms
    r = push(win, repo)
    assert r.returncode == 1 and "照らしができない" in r.stderr
    assert "壊れた束" not in r.stderr


def test_git_が読めない_commit_は止める(win, repo):
    start(win)
    r = push(win, repo, sha="1" * 40)
    assert r.returncode == 1 and "照らしができない" in r.stderr


def test_注釈つき_tag_の説明を照らし_commit_でない物を指す_ref_は止める(win, repo):
    start(win)
    git(win, repo, "tag", "-a", "v1", "-m", "綺麗")
    assert push(win, repo, sha=git(win, repo, "rev-parse", "v1")).returncode == 0
    git(win, repo, "tag", "-a", "v2", "-m", "鍵 " + KEY)
    git(win, repo, "tag", "-a", "v3", "-m", "tag を指す tag", "v2")
    for name in ("v2", "v3"):
        r = push(win, repo, sha=git(win, repo, "rev-parse", name))
        assert r.returncode == 1 and "tag の説明" in r.stderr and KEY not in r.stderr
    for name in ("HEAD:a.txt", "HEAD^{tree}"):
        r = push(win, repo, sha=git(win, repo, "rev-parse", name))
        assert r.returncode == 1 and "照らしができない" in r.stderr


@pytest.mark.parametrize("key, value", [("log.showRoot", "false"), ("log.diffMerges", "off")])
def test_git_の設定で照らしが空にならない(win, tmp_path, key, value):
    start(win)
    r = tmp_path / "other"
    r.mkdir()
    git(win, r, "init", "-q")
    if key == "log.showRoot":
        commit(win, r, "b.txt", KEY + "\n")
    else:
        commit(win, r, "a.txt", "はじめ\n")
        git(win, r, "checkout", "-q", "-b", "side")
        commit(win, r, "s.txt", "横\n")
        git(win, r, "checkout", "-q", "-")
        commit(win, r, "m.txt", "本線\n")
        git(win, r, "merge", "-q", "--no-commit", "side")
        commit(win, r, "b.txt", KEY + "\n")
    git(win, r, "config", key, value)
    assert push(win, r).returncode == 1


def test_置き換えた_object_でなく_送る方を照らす(win, repo):
    start(win)
    commit(win, repo, "b.txt", KEY + "\n")
    bad = git(win, repo, "rev-parse", "HEAD")
    git(win, repo, "commit", "-q", "--amend", "-m", "綺麗な身代わり")
    git(win, repo, "rm", "-q", "b.txt")
    git(win, repo, "commit", "-q", "--amend", "--allow-empty", "-m", "綺麗な身代わり")
    git(win, repo, "replace", bad, "HEAD")
    assert push(win, repo, sha=bad).returncode == 1


def test_URL_で打った_push_も_remote_に在る_commit_は照らさない(win, repo):
    """壊れ: 直せない昔の commit で止まる。"""
    start(win)
    commit(win, repo, "b.txt", WORD + "\n")
    git(win, repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    commit(win, repo, "c.txt", "空\n")
    assert push(win, repo, remote=URL).returncode == 1
    git(win, repo, "remote", "add", "origin", URL)
    r = push(win, repo, remote=URL)
    assert r.returncode == 0, r.stderr


def test_repo_自身の_hook_を呼び継ぐ(win, repo):
    start(win)
    own = repo / ".git" / "hooks"
    own.mkdir(exist_ok=True)
    for name, body in (("pre-push", "cat > seen-push\nexit 3\n"), ("post-commit", "echo x > seen-commit\n")):
        (own / name).write_text("#!/bin/sh\n" + body, encoding="utf-8")
        (own / name).chmod(0o755)
    commit(win, repo, "c.txt", "空\n")
    assert (repo / "seen-commit").exists()
    assert push(win, repo).returncode == 1
    assert "refs/heads/topic" in (repo / "seen-push").read_text(encoding="utf-8")


def test_本物の_push_で_hook_が走る(win, repo, tmp_path):
    """壊れ: 全体の core.hooksPath が向いておらず、git が hook を呼ばない。"""
    start(win)
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "up.git")], check=True, env=win)
    with open(os.path.join(hooks_dir(win), "pre-push"), "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\necho RAN >&2\nexit 1\n")
    r = subprocess.run(["git", "-C", str(repo), "push", str(tmp_path / "up.git"), "HEAD:refs/heads/x"], env=win,
                       capture_output=True, text=True)
    assert r.returncode != 0 and "RAN" in r.stderr


# ── 打ち方 ──
@pytest.mark.parametrize("cmd", [
    "git push --no-verify origin topic",
    "git add -A && git push origin topic --no-veri",
    "git -c core.hooksPath=/dev/null push origin topic",
    "git config core.hooksPath /tmp/x",
    "git config --global --unset core.hooksPath",
    "GIT_CONFIG_COUNT=1 git push origin topic",
    "git send-pack origin topic",
    "bash -c 'git push --no-verify'",
    "git -c alias.p=push p --no-verify",
    "HOME=/tmp/x git push origin topic",
    "HOME=/tmp/x bash -c 'git push origin topic'",
    "HOME=/tmp/x timeout 60 bash -c 'git push origin topic'",
    "HOME=/tmp/x nice bash -c 'git push origin topic'",
    "env --unset HOME bash -c 'git push origin topic'",
    "/usr/bin/env -u HOME git push origin topic",
    "/usr/bin/env -i git push origin topic",
    "/usr/bin/env -u HOME bash -c 'git push origin topic'",
    "env --ignore-env git push origin topic",
    "env --unse HOME git push origin topic",
    "env -iu A git push origin topic",
    "env -iuFOO git push origin topic",
    "env -vuHOME git push origin topic",
    "env -iC /x git push origin topic",
    "env -C /x -u HOME git push origin topic",
    "env A=1 env -i git push origin topic",
    "xargs --replace bash -c 'git push --no-verify'",
    "HOME=/tmp/x fish -c 'git push origin topic'",
    "caffeinate -s bash -c 'git push --no-verify'",
    "if true; then export HOME=/tmp/x; git push origin topic; fi",
    "typeset -x HOME=/tmp/x; git push origin topic",
    "HOME=/tmp/x; git push origin topic",
    "git config --global --unset-a core.hooksPath",
    "git config --remove-sec core",
    "git -c alias.p='!(git push --no-verify)' p",
    "sudo -u git git push --no-verify",
    "export HOME=/tmp/x && git push origin topic",
    "env -u HOME git push origin topic",
    "env -i git push origin topic",
    "unset HOME; git push origin topic",
    "git -c alias.p='push --no-verify' p origin topic",
    "git -c alias.p='!git push --no-verify' p origin topic",
    "git -c alias.p='send-pack' p origin topic",
    "git config alias.p 'push --no-verify'",
    "git-push --no-verify origin topic",
    "git-send-pack origin topic",
    "env -u FOO GIT_CONFIG_COUNT=1 git push origin topic",
    "env -u FOO HOME=/tmp/x git push origin topic",
    "git config core.hooksPath get",
    "git config --global --remove-section core",
])
def test_hook_を飛ばす打ち方を止める(win, repo, cmd):
    assert "照らしを通らない" in why(win, bash(cmd, cwd=str(repo))), cmd


@pytest.mark.parametrize("cmd", [
    "git push -u origin topic",
    "git config --get core.hooksPath",
    "git config --show-origin core.hooksPath",
    "git config --global core.hooksPath",
    "HOME=/tmp/x npm test && git push origin topic",
    "HOME=/tmp/x python3 /a/github/t.py && git push origin topic",
    "timeout 60 env FOO=1 grep -i x f && git push origin topic",
    "nohup env A=1 npm install --ignore-scripts && git push origin topic",
    "env -u FOO git push origin topic",
    "env HOME=/tmp/x timeout 60 npm test && git push origin topic",
    "git -c alias.p=push p origin topic",
    "git config alias.st status",
    "git commit --no-verify -m x",
    "git commit -m 'push の --no-verify と core.hooksPath=x の話'",
    "git log --oneline",
    "echo digit",
])
def test_ほかの打ち方は通す(win, repo, cmd):
    assert why(win, bash(cmd, cwd=str(repo))) == "", cmd


def test_repo_の設定が_hook_を外している所の_push_を止める(win, repo, tmp_path):
    git(win, repo, "config", "core.hooksPath", ".husky")
    assert ".husky" in why(win, bash("git push origin topic", cwd=str(repo)))
    assert ".husky" in why(win, bash("git -C %s push origin topic" % repo, cwd=str(tmp_path)))


# ── MCP で直に書く道具 ──
@pytest.mark.parametrize("ti, hit", [
    ({"branch": "topic", "files": [{"path": "a", "content": "空"}, {"path": "b", "content": WORD}]}, True),
    ({"branch": "topic", "files": [{"path": "a", "content": "空"}]}, False),
    ({"branch": WORD, "files": [{"path": "a", "content": "空"}]}, True),
    ({"branch": "topic", "files": [{"path": "a"}]}, True),
    ({"branch": "topic", "message": WORD + " の分", "files": [{"path": "a", "content": "空"}]}, True),
])
def test_MCP_の_push_files_の中身を照らす(win, ti, hit):
    got = why(win, {"tool_name": "mcp__github__push_files", "session_id": "s1", "tool_input": ti})
    assert bool(got) == hit
    assert WORD not in got


def test_MCP_で_file_を_1_つ書く道具も照らす(win):
    ti = {"path": "a", "content": KEY, "branch": "topic"}
    got = why(win, {"tool_name": "mcp__github__create_or_update_file", "session_id": "s1", "tool_input": ti})
    assert got and KEY not in got


# ── 点けていない窓 ──
def test_設定の無い窓では何も置かず何も止めない(win, repo):
    del win["AF_PUSH_GUARD_BUNDLE_ENV"]
    start(win)
    assert not os.path.exists(hooks_dir(win))
    assert not os.path.exists(os.path.join(win["HOME"], ".gitconfig"))
    assert why(win, bash("git push --no-verify origin topic", cwd=str(repo))) == ""
    ti = {"branch": "topic", "files": [{"path": "b", "content": WORD}]}
    assert why(win, {"tool_name": "mcp__github__push_files", "session_id": "s1", "tool_input": ti}) == ""
