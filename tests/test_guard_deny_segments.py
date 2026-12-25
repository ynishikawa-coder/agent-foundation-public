"""settings の deny（Bash の行）を、複合の命令の一つ一つと言い換えの形にも当てる見張り（deny_segments）。

見張る壊れ:
- 前置き・区切り・sh -c を挟んだ命令が、deny の行をすり抜ける。
- deny に無い類（削除の push など）まで止める＝新しく止める物を勝手に足す。
- deny の無い窓で何かを止める。引用符の中の文や、関係の無い push を止める。
hook は本物の guard.py を通して回す（deny は一時の repo の .claude/settings.json に書く）。
"""
import json

import pytest

from test_guard import bash, denied, env  # noqa: F401  （env は fixture）

# 2 つの窓の deny の形（強制・削除・main・根の rm -r・sudo の行を持つ窓／削除の行を持たない窓）
FULL = ["git push --force*", "git push -f*", "git push --delete*", "git push origin --delete*", "sudo:*",
        "rm -rf /", "rm -rf / *", "rm -rf ~", "git push origin main", "git push origin main *", "git push *:main",
        "git push *:main *"]
NO_DELETE = ["git push --force*", "git push -f*", "rm -rf /*", "rm -rf ~*", "sudo:*", "git push origin main",
             "git push origin main *", "git push *:main"]


@pytest.fixture
def deny(env, tmp_path):
    """repo の根の .claude/settings.json に deny を書く口。利用者の settings は空の置き場へ逃がす（手元の deny を混ぜない）。"""
    env["CLAUDE_CONFIG_DIR"] = str(tmp_path / "userconf")
    proj = tmp_path / "proj"

    def write(rows):
        (proj / ".claude").mkdir(exist_ok=True)
        (proj / ".claude" / "settings.json").write_text(
            json.dumps({"permissions": {"deny": ["Bash(%s)" % r for r in rows]}}), encoding="utf-8")
        return str(proj)
    return write


@pytest.mark.parametrize("cmd", [
    "cd sub && git push --force",
    "env GIT_TRACE=1 git -C . push -f origin topic",
    "bash -c 'git push origin +topic'",
    "env -u FOO git push --force",
    "env --unset FOO bash -c 'git push origin +topic'",
    "timeout -s KILL 60 git push --force",
    "caffeinate -s rm -rf ~/work",
    "caffeinate -s bash -c 'rm -rf ~/work'",
    "caffeinate -u sudo ls",
    "command time -a rm -rf ~/work",
    "stdbuf -o L rm -rf ~/work",
    "/usr/bin/env rm -rf ~/work",
    "/usr/bin/env bash -c 'git push -f'",
    "bash -lc 'rm -rf ~/work'",
    "xargs -I {} rm -rf ~/work",
    "ls | xargs --replace rm -rf ~/work/{}",
    "xargs --replace={} rm -rf ~/work/{}",
    "xargs --replace bash -c 'rm -rf ~/work'",
    "env -a x rm -rf ~/work",
    "env -iu A rm -rf ~/work",
    "eval rm -rf ~/work -abc x",
    "bash -cx 'rm -rf ~/work'",
    "bash -c -x 'rm -rf ~/work'",
    "nice -n 10 timeout -k 5 60 rm -rf ~/work",
    "git push --mirror",
    "git -c alias.p=push p origin topic",
    "true; sudo ls",
    "git status && git push origin topic:main",
    "echo x | rm -rf ~/work",
    "(cd /; rm -rf /etc)",
    'echo "$(git push -f)"',
    'git commit -m "docs: `git push --force` を足す"',
    "cat <<EOF\n$(git push origin +topic)\nEOF",
    "cat <<\\EOF\nhello\nEOF\ngit push -f origin x",
    'cat <<E"OF"\nhello\nEOF\ngit push -f origin x',
    "cat <<EOF\nhello\nEO\ngit push -f origin x",
])
def test_前置きや区切りを挟んだ_deny_と同じ意図の命令は止める(env, deny, cmd):
    """壊れ: 区切り・env・git -C・sh -c・+refspec・alias・別の行き先の書き方、二重引用符や heredoc の中でも走る $( )・` `、
    heredoc の終わりの語の書き方（\\EOF・E"OF"）や閉じない heredoc で、deny の行を抜ける。"""
    cwd = deny(FULL)
    assert denied(env, bash(cmd, cwd=cwd)), cmd


@pytest.mark.parametrize("cmd", [
    "git push origin topic",
    "git commit -m 'note: git push --force は使わない'",
    "rm -rf build && ls",
    "rm -rf /tmp/af-work",
    "git log --oneline | head",
    'git commit -m "note; rm -rf ~/x の形"',
    'gh api repos/o/r/issues/1/comments -f body="見た: (git push -f は止まる)"',
    "git commit -m 'docs: `git push --force` を deny に足す'",
    "git commit -F - <<'EOF'\nmain へは git push origin main でなく PR で\nrm -rf ~ も止まる\nEOF\n",
    "git -c push.default=current push origin topic",
    "gh api repos/o/r/issues/1/comments -f body=\"$(cat <<'EOF'\n1) `git push -f` は止まる\nEOF\n)\"",
    "git commit -F - <<\\EOF\ngit push -f は使わない\nEOF",
])
def test_deny_と同じ意図でない命令は通す(env, deny, cmd):
    """壊れ: 普段の push・引用符や heredoc の中の文（区切りの字・閉じ括弧を含む物も）・強制や削除の働きの無い設定・repo の中の相対の削除・
    /tmp の下の削除まで止める。"""
    cwd = deny(FULL)
    assert not denied(env, bash(cmd, cwd=cwd)), cmd


def test_deny_に削除の行が無い窓では削除の_push_を新しく止めない(env, deny):
    """壊れ: deny に無い類（:refspec・--delete の削除）まで止める＝窓の deny を超えて新しく止める物を足す。"""
    cwd = deny(NO_DELETE)
    assert not denied(env, bash("cd sub && git push origin :old-topic", cwd=cwd))
    assert not denied(env, bash("git fetch && git push origin --delete old-topic", cwd=cwd))
    assert denied(env, bash("git fetch && git push origin +old-topic", cwd=cwd))   # 強制の類は在る


def test_deny_の無い窓では何も止めない(env, tmp_path):
    """壊れ: settings に deny の無い窓で、見張りが自前の止めを持ち込む。"""
    env["CLAUDE_CONFIG_DIR"] = str(tmp_path / "userconf")
    cwd = str(tmp_path / "proj")
    for cmd in ("cd sub && git push --force", "true; rm -rf /", "git push origin HEAD:main"):
        assert not denied(env, bash(cmd, cwd=cwd)), cmd


def test_利用者の_settings_の_deny_も当てる(env, tmp_path):
    """壊れ: 利用者の ~/.claude（CLAUDE_CONFIG_DIR）の deny を読まず、repo に deny の無い窓で抜ける。"""
    conf = tmp_path / "userconf"
    conf.mkdir()
    (conf / "settings.json").write_text(json.dumps({"permissions": {"deny": ["Bash(sudo:*)"]}}), encoding="utf-8")
    env["CLAUDE_CONFIG_DIR"] = str(conf)
    assert denied(env, bash("ls && sudo rm x", cwd=str(tmp_path / "proj")))
