"""入れ直しと記録の後片付け（原因の台帳の 5 行の束）の受け入れの試験。

1. サブエージェント（isSidechain）の行を外すのは会話ログの読み 1 か所（main_rows）: last_used と _used が同じ行を同じに数える。
2. 先端で畳まれた差し込みの file は、古い窓でも入っている古い本文で差し込まない。
3. 外せなかった plugin は入口の記録（setup.json の left）と起動の知らせに名指す。
4. 版ごと・窓ごとの記録は古い物を消し、今の版と立っている窓の記録は残す。
5. project scope で入った畳んだ plugin は、その repo の有効の行（enabledPlugins）と入った写し（skill）まで消す。
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import test_setup_plugins as tsp
from test_core_plugin import PLUGIN, Foundation, _commit, _git

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugins" / "core" / "scripts"))
sys.path.insert(0, str(ROOT / "scripts"))
import kaku  # noqa: E402
import setup_plugins  # noqa: E402

M = kaku.MARKET


# ── 1. サブエージェントの行の外しは 1 か所 ──

def _row(kind, n=None, side=False, **extra):
    r = {"type": kind, "isSidechain": side, **extra}
    if n is not None:
        r["message"] = {"usage": {"input_tokens": n, "cache_read_input_tokens": 1}}
    return json.dumps(r)


def test_1_サブエージェントの行が混ざった会話ログで_last_used_と_used_は同じ行を同じに数える(tmp_path):
    lines = [_row("assistant", 100), _row("user"), _row("assistant", 900, side=True),
             _row("system", side=True, subtype="compact_boundary"), _row("user", side=True)]
    log = tmp_path / "t.jsonl"
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    counted = [n for n in map(kaku._used, kaku.main_rows(lines)) if n is not None]
    assert counted == [101]                        # 本筋の行だけ（サブエージェントの 900 も、サブエージェントの要約の印も数えない）
    assert kaku.last_used(str(log)) == counted[0]  # last_used も同じ行を同じに数える
    assert all(not r.get("isSidechain") for r in kaku.main_rows(lines))


def test_1_注入_本筋の行が無ければ_None(tmp_path):
    lines = [_row("assistant", 900, side=True)]
    log = tmp_path / "t.jsonl"
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert kaku.last_used(str(log)) is None and list(kaku.main_rows(lines)) == []


# ── 2. 先端で畳まれた file は差し込まない ──

def _catalog(tmp_path, monkeypatch, drop: str):
    f = Foundation(tmp_path)
    core = {f"plugins/core/{p.name}": f"{p.name} の先端の本文\n" for p in kaku.injected()}
    _commit(f.work, core, "核と振る舞いの既定")
    _git(f.work, "rm", "-q", f"plugins/core/{drop}")
    _git(f.work, "commit", "-q", "-m", f"{drop} を畳む")
    _git(f.work, "push", "-q", "origin", "HEAD:main")
    tip = _git(f.work, "rev-parse", "HEAD")
    monkeypatch.setattr(kaku, "catalog_source", lambda: ({"installLocation": str(f.work)}, None))
    return tip


def test_2_先端で畳まれた_file_は古い窓でも差し込まない(tmp_path, monkeypatch):
    head, gone = (p.name for p in kaku.injected())
    texts = kaku.tip_texts(_catalog(tmp_path, monkeypatch, gone))
    assert texts[gone] == kaku.TIP_GONE and texts[head].startswith(f"{head} の先端の本文")
    text = kaku.inject_text(texts)
    installed = (PLUGIN / gone).read_text(encoding="utf-8")
    assert text.startswith(f"{head} の先端の本文")
    assert installed.splitlines()[0] not in text and kaku.TIP_GONE not in text  # 入っている古い本文も印の字も出さない
    assert kaku.unreadable_tip_text(texts) == ""   # 畳まれた物を「読めなかった」と取り違えない


def test_2_起動の後に畳まれた_file_は問いの道で1回知らせ_本文を送らない(tmp_path, monkeypatch):
    head, gone = (p.name for p in kaku.injected())
    texts = kaku.tip_texts(_catalog(tmp_path, monkeypatch, gone))
    had = kaku.seen_digests({head: texts[head], gone: "前の本文\n"})
    note = kaku.changed_core_text("e" * 40, texts, had)
    assert f"{gone} は畳まれた" in (note or "") and "前の本文" not in (note or "")
    seen = {**had, **{k: v or kaku.TIP_UNREADABLE for k, v in kaku.core_digests(texts).items()}}
    assert not kaku.changed_core_text("e" * 40, texts, seen)  # 2 度目は言い直さない


def test_2_注入_先端の_commit_が読めない時は畳まれたと読まない(tmp_path, monkeypatch):
    _catalog(tmp_path, monkeypatch, [p.name for p in kaku.injected()][1])
    assert set(kaku.tip_texts("f" * 40).values()) == {None}


# ── 3. 外せなかった plugin の名指し ──

def _fake(scoped=True):
    """作り物の claude に uninstall を足す（scope ごとに行を外し、打った所の dir も記録する）。"""
    return tsp.FAKE.replace('    f.write(" ".join(sys.argv[1:]) + "\\n")',
                            '    f.write(" ".join(sys.argv[1:]) + (" @" + os.getcwd() if sys.argv[2:3] == ["uninstall"] else "") + "\\n")') + r'''
elif a[:2] == ["plugin", "uninstall"]:
    if a[2].split("@")[0] in broken:
        sys.exit(1)
    scope = a[a.index("--scope") + 1]
    rows = [r for r in table["plugins"].get(a[2], []) if r.get("scope") != scope]
    if rows:
        table["plugins"][a[2]] = rows
    else:
        table["plugins"].pop(a[2], None)
    table_path.write_text(json.dumps(table))
'''


def _seed(tmp_path, rows: dict):
    p = tmp_path / "home" / ".claude" / "plugins" / "installed_plugins.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"version": 2, "plugins": rows}), encoding="utf-8")
    return p


def _user(k):
    return [{"scope": "user", "installPath": f"/x/{k}", "gitCommitSha": "a" * 40}]


def test_3_外せなかった_plugin_は入口の記録と起動の知らせに名指す(tmp_path, monkeypatch):
    monkeypatch.setattr(tsp, "FAKE", _fake())
    root = tsp.foundation(tmp_path, ["core"])
    _seed(tmp_path, {f"core@{M}": _user("core"), f"session-watch@{M}": _user("sw")})
    r, _, note, home = tsp.run(tmp_path, root, broken="session-watch")
    assert r.returncode == 1 and "外せない: session-watch" in note
    state = json.loads((home / ".claude" / "af-foundation" / "setup.json").read_text(encoding="utf-8"))
    assert state["left"] == ["session-watch"] and state["removed"] == []
    monkeypatch.setattr(kaku, "catalog_source", lambda: ({"installLocation": "/x"}, None))
    monkeypatch.setattr(kaku, "installed_sha", lambda: "a" * 40)
    monkeypatch.setattr(kaku, "setup_record", lambda: (state, None))
    monkeypatch.setattr(kaku, "catalog_at", lambda loc, sha: {"plugins": []})
    monkeypatch.setattr(kaku, "_foundation_rows", lambda: {})
    monkeypatch.setattr(kaku, "_enabled", lambda: set())
    assert "外せなかった: session-watch" in (kaku._setup_text() or "")
    monkeypatch.setattr(kaku, "setup_record", lambda: ({**state, "left": []}, None))
    assert kaku._setup_text() is None  # 注入: 外せた時は名指さない


def test_3_外せた時の記録は_left_が空(tmp_path, monkeypatch):
    monkeypatch.setattr(tsp, "FAKE", _fake())
    root = tsp.foundation(tmp_path, ["core"])
    _seed(tmp_path, {f"core@{M}": _user("core"), f"session-watch@{M}": _user("sw")})
    r, _, _, home = tsp.run(tmp_path, root)
    state = json.loads((home / ".claude" / "af-foundation" / "setup.json").read_text(encoding="utf-8"))
    assert r.returncode == 0 and state["left"] == [] and state["removed"] == ["session-watch"]


# ── 4. 版ごと・窓ごとの記録の後片付け ──

def test_4_三つ版が進んだ箱で古い版の記録は消え_今の版と窓の記録は残る(tmp_path, monkeypatch):
    olds = tmp_path / "olds"
    olds.mkdir()
    root = tsp.foundation(tmp_path, ["core"])
    d = tmp_path / "home" / ".claude" / "af-foundation"
    up = tmp_path / "upstream"
    shas = []
    for i in range(3):
        if i:
            (up / f"v{i}.txt").write_text(f"{i}\n", encoding="utf-8")
            tsp.git(up, "add", "-A")
            tsp.git(up, "commit", "-qm", f"v{i + 1}")
        r, _, _, _ = tsp.run(tmp_path, root, AF_KAKU_OLDS_CACHE=str(olds))
        assert r.returncode == 0, r.stdout + r.stderr
        shas.append(json.loads((d / "setup.json").read_text(encoding="utf-8"))["catalog_sha"])
        if i == 0:
            old = time.time() - 30 * 86400
            for name in ("gone.json", "gone.context"):
                (d / name).write_text("{}", encoding="utf-8")
                os.utime(d / name, (old, old))
            (olds / "aged.json").write_text("{}", encoding="utf-8")
            os.utime(olds / "aged.json", (old, old))
            for name in ("s1.json", "s1.context"):
                (d / name).write_text("{}", encoding="utf-8")
            (olds / "now.json").write_text("{}", encoding="utf-8")
    assert len(set(shas)) == 3
    left = {f.name for f in d.iterdir()}
    assert f"setup-{shas[2]}.json" in left and "setup.json" in left
    assert f"setup-{shas[0]}.json" not in left and f"setup-{shas[1]}.json" not in left
    assert {"s1.json", "s1.context"} <= left and not {"gone.json", "gone.context"} & left
    assert {f.name for f in olds.iterdir()} == {"now.json"}


def test_4_その版の写しが在る間は前の版の記録を残す(tmp_path, monkeypatch):
    """注入: 動きうる版（plugin core の写しが在る）の記録まで消す形を戻すと赤（起動の hook が版の名で記録を引けなくなる）。"""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("AF_KAKU_OLDS_CACHE", str(tmp_path / "olds"))
    d = tmp_path / ".claude" / "af-foundation"
    d.mkdir(parents=True)
    run_, dead, now = "b" * 40, "c" * 40, "d" * 40
    for sha in (run_, dead, now):
        (d / f"setup-{sha}.json").write_text("{}", encoding="utf-8")
    (tmp_path / ".claude" / "plugins" / "cache" / M / "core" / run_[:12]).mkdir(parents=True)
    gone = setup_plugins.prune(d, now, M)
    assert [f.name for f in gone] == [f"setup-{dead}.json"]
    assert {f.name for f in d.iterdir()} == {f"setup-{run_}.json", f"setup-{now}.json"}


def test_4_KEEP_DAYS_より前に立った窓の版の記録も_写しが在れば残す(tmp_path, monkeypatch):
    """受け入れ 3: 14 日より前に立ち今も動く窓（その版の記録の mtime が古い）の setup-<版>.json を、日付だけで消さない。
    写しが無い版の記録は、古ければ同じく消える。"""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("AF_KAKU_OLDS_CACHE", str(tmp_path / "olds"))
    d = tmp_path / ".claude" / "af-foundation"
    d.mkdir(parents=True)
    run_, dead, now = "b" * 40, "c" * 40, "d" * 40
    aged = time.time() - (setup_plugins.KEEP_DAYS + 16) * 86400
    for sha in (run_, dead, now):
        (d / f"setup-{sha}.json").write_text("{}", encoding="utf-8")
        os.utime(d / f"setup-{sha}.json", (aged, aged))
    (tmp_path / ".claude" / "plugins" / "cache" / M / "core" / run_[:12]).mkdir(parents=True)
    gone = setup_plugins.prune(d, now, M)
    assert [f.name for f in gone] == [f"setup-{dead}.json"]
    assert {f.name for f in d.iterdir()} == {f"setup-{run_}.json", f"setup-{now}.json"}


# ── 5. project scope で入った畳んだ plugin の後片付け ──

def test_5_project_scope_の有効の行と_skill_の写しまで消す(tmp_path, monkeypatch):
    monkeypatch.setattr(tsp, "FAKE", _fake())
    root = tsp.foundation(tmp_path, ["core"])
    repo = tmp_path / "repo"
    (repo / ".claude").mkdir(parents=True)
    settings = repo / ".claude" / "settings.json"
    settings.write_text(json.dumps({"enabledPlugins": {f"session-watch@{M}": True, "mine@my-market": True},
                                    "permissions": {"allow": ["Bash(ls)"]}}), encoding="utf-8")
    copy = tmp_path / "home" / ".claude" / "plugins" / "cache" / M / "session-watch" / "c749925771cd"
    (copy / "skills" / "watch").mkdir(parents=True)
    (copy / "skills" / "watch" / "SKILL.md").write_text("x\n", encoding="utf-8")
    ledger = _seed(tmp_path, {f"core@{M}": _user("core"), f"session-watch@{M}": [
        {"scope": "project", "projectPath": str(repo), "installPath": str(copy), "gitCommitSha": "a" * 40}]})
    r, log, _, _ = tsp.run(tmp_path, root)
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"plugin uninstall session-watch@{M} --scope project @{repo}" in log  # その repo で外す
    assert f"session-watch@{M}" not in json.loads(ledger.read_text(encoding="utf-8"))["plugins"]
    data = json.loads(settings.read_text(encoding="utf-8"))
    assert data == {"enabledPlugins": {"mine@my-market": True}, "permissions": {"allow": ["Bash(ls)"]}}  # 形はそのまま
    assert not copy.parent.exists()


def test_5_注入_別の_scope_で入っている間は写しを消さず_外せない物は名指す(tmp_path, monkeypatch):
    monkeypatch.setattr(tsp, "FAKE", _fake())
    root = tsp.foundation(tmp_path, ["core"])
    copy = tmp_path / "home" / ".claude" / "plugins" / "cache" / M / "session-watch" / "c749925771cd"
    copy.mkdir(parents=True)
    _seed(tmp_path, {f"core@{M}": _user("core"), f"session-watch@{M}": [
        *_user("sw"), {"scope": "project", "projectPath": str(tmp_path / "消えた repo"), "installPath": str(copy)}]})
    r, _, note, home = tsp.run(tmp_path, root)
    state = json.loads((home / ".claude" / "af-foundation" / "setup.json").read_text(encoding="utf-8"))
    assert r.returncode == 1 and state["left"] == ["session-watch"] and "外せない: session-watch" in note
    assert copy.exists()  # project の行が残る間は写しを消さない
