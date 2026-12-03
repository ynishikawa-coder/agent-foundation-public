"""PR 本文を土台の PR の型と差分に照らす道具（plugins/checker/scripts/pr_body.py）の振る舞い。

意図: PR 本文の欄の抜けと、書いた「触る path」と差分のずれを機械で見つけ、型に無い見出しや repo だけの値で照らさない事を示す。
課題: 使う側の repo が型の見出しとタスクの URL の形を写した照らしを自前で持ち、型が変わると古い見出しで照らした。
原因: 土台に PR 本文を照らす道具が無く、型と値を写して作るしか無かった。
入力は全部作り物（一時の git の repo・作り物の型・example.invalid の URL）。
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "plugins" / "checker" / "scripts" / "pr_body.py"
KATA = "job: <YYYYMMDD-話題>\n\n## 何をどう変えたか\n<!-- 注 -->\n\n## 確かめ\n\n## 使う側の写しの残り\n"
GOOD = "job: 20990101-x\n\n## 何をどう変えたか\nした\n\n## 確かめ\n緑\n"


def env(**extra):
    e = {k: v for k, v in os.environ.items()
         if not k.startswith(("GIT_", "AF_", "SKILL_VALUES", "CLAUDE_PROJECT_DIR", "GITHUB_STEP_SUMMARY"))}
    e["PYTHONDONTWRITEBYTECODE"] = "1"
    e.update(extra)
    return e


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                    "-c", "core.hooksPath=" + os.devnull, *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    (r / "a.txt").write_text("1\n", encoding="utf-8")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "base")
    git(r, "branch", "base")
    (r / "a.txt").write_text("2\n", encoding="utf-8")
    (r / "仕組み").mkdir()
    (r / "仕組み" / "b.py").write_text("x = 1\n", encoding="utf-8")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "change")
    (tmp_path / "kata.md").write_text(KATA, encoding="utf-8")
    return r


def run(repo, *args, body=None, extra_env=None):
    if body is not None:
        (repo.parent / "body.md").write_text(body, encoding="utf-8")
    return subprocess.run([sys.executable, str(TOOL), *args], cwd=repo, env=env(**(extra_env or {})),
                          capture_output=True, text=True)


def check(repo, body, *more, **kw):
    return run(repo, "check", "--body-file", str(repo.parent / "body.md"), "--template",
               str(repo.parent / "kata.md"), *more, "base", body=body, **kw)


def table(repo, values):
    (repo / "config").mkdir(exist_ok=True)
    (repo / "config" / "skill-values.json").write_text(
        json.dumps({"checker": {"review-pr": values}}, ensure_ascii=False), encoding="utf-8")


def test_lines_は差分から触る_path_の行を起こす(repo):
    r = run(repo, "lines", "base")
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "触る path: `a.txt`・`仕組み/b.py`"


def test_型の見出しが揃い触る_path_の行が無い本文は合う(repo):
    r = check(repo, GOOD)
    assert (r.returncode, r.stdout.strip()) == (0, "#合わない 0"), r.stderr


def test_型の見出しの抜けを名指す_土台だけの欄は照らさない(repo):
    r = check(repo, "## 何をどう変えたか\nした\n")
    assert r.returncode == 1
    assert "欄が無い: ## 確かめ" in r.stdout and "使う側の写しの残り" not in r.stdout


def test_型に無い見出しは照らさない(repo):
    r = check(repo, GOOD + "\n## 型に無い欄\nx\n")
    assert r.returncode == 0, r.stdout


def test_書いた触る_path_が差分と合えば通し_ずれを両向きに名指す(repo):
    assert check(repo, GOOD + "触る path: `a.txt`・`仕組み/b.py`\n").returncode == 0
    r = check(repo, GOOD + "触る path: `a.txt`・`c.txt`\n")
    assert r.returncode == 1
    assert "差分に在るのに触る path に無い: 仕組み/b.py" in r.stdout
    assert "触る path に在るのに差分に無い: c.txt" in r.stdout
    assert r.stdout.strip().endswith("#合わない 2")


def test_触る_path_の行が2つなら合わない(repo):
    r = check(repo, GOOD + "触る path: `a.txt`\n触る path: `仕組み/b.py`\n")
    assert r.returncode == 1 and "1 つでない（2 行）" in r.stdout


def test_値の表で触る_path_の行を必ず書かせる(repo):
    table(repo, {"pr_body_touched_required": True})
    r = check(repo, GOOD)
    assert r.returncode == 1 and "1 つでない（0 行）" in r.stdout


def test_値の表のタスクの_URL_の形を最初の見出しの節に当てる(repo):
    table(repo, {"pr_body_task_url": [r"https://example\.invalid/task/\S+"]})
    r = check(repo, GOOD)
    assert r.returncode == 1 and "「何をどう変えたか」にタスクの URL が無い" in r.stdout
    ok = GOOD.replace("した\n", "した https://example.invalid/task/1\n")
    assert check(repo, ok).returncode == 0
    elsewhere = GOOD.replace("緑\n", "緑 https://example.invalid/task/1\n")
    assert check(repo, elsewhere).returncode == 1, "最初の見出しの外の URL で通した"


def test_注の中の行は照らさない(repo):
    r = check(repo, GOOD + "<!--\n触る path: `c.txt`\n-->\n")
    assert r.returncode == 0, r.stdout


@pytest.mark.parametrize("case", ["型が無い", "基点が無い", "値の表が壊れた", "使い方"])
def test_照らせない時は2で止まる(repo, case):
    if case == "型が無い":
        r = run(repo, "check", "--body-file", str(repo.parent / "body.md"), "--template",
                str(repo.parent / "無い.md"), "base", body=GOOD)
    elif case == "基点が無い":
        r = run(repo, "check", "--body-file", str(repo.parent / "body.md"), "--template",
                str(repo.parent / "kata.md"), "無い枝", body=GOOD)
    elif case == "値の表が壊れた":
        table(repo, {"pr_body_touched_required": "はい"})
        r = check(repo, GOOD)
    else:
        r = run(repo, "check", "--repo", "o/n", "--body-file", "x")
    assert r.returncode == 2 and r.stderr.startswith("pr_body: "), (r.stdout, r.stderr)


def test_ci_は警告と要約に出していつも0(repo, tmp_path):
    summary = tmp_path / "summary.md"
    r = check(repo, "## 何をどう変えたか\nした\n%\n", "--ci", extra_env={"GITHUB_STEP_SUMMARY": str(summary)})
    assert r.returncode == 0
    assert "::warning title=PR 本文が型と差分に合わない::欄が無い: ## 確かめ" in r.stdout
    assert "欄が無い: ## 確かめ" in summary.read_text(encoding="utf-8")
    bad = run(repo, "check", "--ci", "--body-file", str(repo.parent / "body.md"), "--template",
              str(repo.parent / "無い.md"), "base", extra_env={"GITHUB_STEP_SUMMARY": str(tmp_path / "無い" / "s.md")})
    assert bad.returncode == 0 and "#照らせない" in bad.stdout
    assert bad.stdout.count("::warning") == 2, "照らせない訳と要約に書けない訳の両方を警告に出す"
