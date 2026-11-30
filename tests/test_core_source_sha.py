"""目録の出所の ref が commit の SHA の時、照らす先端は「その SHA が出所の main に入ったか」で決める。

意図: 目録の古さの判じが確かめた事だけで決まり、分からない時は分からないと言う。
課題: (1) plugin-smoke は PR の先端を `marketplace add <repo>#<SHA>` で入れる。その窓を main と比べて「古い」と
      取り違えた（直した: SHA は SHA と比べる）。(2) その直しで SHA の ref はいつもそれ自身を先端として返し、
      main に入った古い SHA で止めた目録は、main が進んでも「古くない」と出た。
原因: SHA の ref が「動かない」事と「照らす先端」を同じ物と見ていた（SHA が main の歴史に入ったかを確かめていなかった）。
解決: SHA が出所の main の歴史に入っていれば main の先端と比べる。入っていなければ（PR の先端）その SHA と比べる。
      出所に聞けない・歴史を足しても決められない時は Incomparable（「古くない」と読ませない）。
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess

import pytest

from test_core_plugin import Foundation, _commit, _git, kaku
from test_setup_plugins import ROOT

PR_TIP = "1" * 40


def _loc(f: Foundation) -> str:
    return str(f.home / ".claude" / "plugins" / "marketplaces" / "agent-foundation")


def _setup_plugins():
    spec = importlib.util.spec_from_file_location("setup_plugins_under_test", ROOT / "scripts" / "setup_plugins.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _pr_head(f: Foundation) -> str:
    """main に入っていない PR の先端（出所の別の枝に置き、目録の clone へ取っておく＝plugin-smoke が入れる形）。"""
    _git(f.work, "checkout", "-q", "-b", "pr", f.installed)
    (f.work / "plugins" / "core" / "核.md").write_text("PR の核\n", encoding="utf-8")
    _git(f.work, "commit", "-q", "-am", "PR")
    _git(f.work, "push", "-q", "origin", "pr")
    pr = _git(f.work, "rev-parse", "HEAD")
    _git(f.work, "checkout", "-q", "main")
    return pr


def _pin(f: Foundation, sha: str) -> None:
    """目録を SHA で止める（`marketplace add <repo>#<SHA>`）。入った版もその SHA。"""
    plugins = f.home / ".claude" / "plugins"
    known = json.loads((plugins / "known_marketplaces.json").read_text())
    known["agent-foundation"]["source"]["ref"] = sha
    (plugins / "known_marketplaces.json").write_text(json.dumps(known))
    table = json.loads((plugins / "installed_plugins.json").read_text())
    table["plugins"]["core@agent-foundation"][0]["gitCommitSha"] = sha
    (plugins / "installed_plugins.json").write_text(json.dumps(table))
    subprocess.run(["git", "-C", _loc(f), "fetch", "-q", "origin", sha], check=True, capture_output=True)
    _git(_loc(f), "checkout", "-q", sha)


def test_main_に入った_SHA_で止めた目録は_main_が進むと古い(tmp_path, monkeypatch):
    """受け入れ 1: SHA で止めた目録・main がその先へ進んだ → 古いと出る（直す前の main では「古くない」で赤）。"""
    f = Foundation(tmp_path)
    f.install()
    _pin(f, f.installed)
    f.hook("inject")
    main_now = _commit(f.work, {"plugins/core/核.md": "核 2\n"}, "急ぎの安全: main が進む")
    monkeypatch.setenv("HOME", str(f.home))
    got = kaku.freshness()
    assert (got["installed"], got["main"], got["plugins"]) == (f.installed, main_now, ["core"])
    told = f.hook("fresh")
    assert "新しい核をここで読み" in told and "核 2" in told


def test_main_の先端の_SHA_で止めた目録は古くない(tmp_path):
    f = Foundation(tmp_path)
    f.install()
    assert kaku.source_tip(_loc(f), f.installed) == f.installed


def test_main_に入っていない_PR_の先端の_SHA_はその_SHA_と比べる(tmp_path):
    """plugin-smoke の形: PR の先端で入れた窓を main と比べて「古い」と取り違えない。"""
    f = Foundation(tmp_path)
    f.install()
    pr = _pr_head(f)
    _commit(f.work, {"plugins/core/核.md": "核 2\n"}, "main が進む")
    subprocess.run(["git", "-C", _loc(f), "fetch", "-q", "origin", "pr"], check=True, capture_output=True)
    assert kaku.source_tip(_loc(f), pr) == pr


def test_浅い目録の_clone_でも歴史を足して_main_に入ったかを決める(tmp_path):
    f = Foundation(tmp_path)
    old = f.installed
    for i in range(3):
        _commit(f.work, {"docs/a.md": f"{i}\n"}, f"main が進む {i}")
    main_now = _commit(f.work, {"plugins/core/核.md": "核 2\n"}, "main が進む")
    loc = f.home / ".claude" / "plugins" / "marketplaces" / "agent-foundation"
    subprocess.run(["git", "clone", "-q", "--depth=1", f"file://{f.remote}", str(loc)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(loc), "fetch", "-q", "--depth=1", "origin", old], check=True, capture_output=True)
    assert kaku.source_tip(str(loc), old) == main_now


def test_SHA_の_ref_は出所に聞けない時_分からないと言う(tmp_path):
    """出所の main を聞けない時は、止めた SHA を「古くない」と読ませない。"""
    f = Foundation(tmp_path)
    f.install()
    shutil.rmtree(f.remote)
    with pytest.raises(kaku.Incomparable, match="main に入ったか"):
        kaku.source_tip(_loc(f), f.installed)
    with pytest.raises(kaku.Incomparable):
        kaku.source_tip(_loc(f), "main")


def test_SHA_が目録の_clone_に無く取れない時も分からないと言う(tmp_path):
    f = Foundation(tmp_path)
    f.install()
    _commit(f.work, {"plugins/core/核.md": "核 2\n"}, "main が進む")
    with pytest.raises(kaku.Incomparable, match="取っても来られない"):
        kaku.source_tip(_loc(f), "1" * 40)


@pytest.mark.parametrize("ref", ["1" * 39, "1" * 41, "G" * 40, "claude/20261130-日本語の枝"])
def test_SHA_でない_ref_は今までどおり出所の枝を聞く(tmp_path, ref):
    f = Foundation(tmp_path)
    f.install()
    main_now = subprocess.run(["git", "-C", str(f.work), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    assert kaku.source_tip(_loc(f), ref) == main_now


def test_入口の_main_tip_も同じ口で_SHA_の目録を照らす(tmp_path, monkeypatch):
    f = Foundation(tmp_path)
    f.install()
    pr = _pr_head(f)
    main_now = _commit(f.work, {"plugins/core/核.md": "核 2\n"}, "main が進む")
    subprocess.run(["git", "-C", _loc(f), "fetch", "-q", "origin", "pr"], check=True, capture_output=True)
    sp = _setup_plugins()
    monkeypatch.setattr(sp, "ROOT", _loc(f))
    monkeypatch.setattr(sp, "root_is_clone", lambda market: True)
    for ref, want in ((pr, pr), (f.installed, main_now)):
        entry = {"source": {"source": "github", "repo": kaku.UPSTREAM, "ref": ref}, "installLocation": _loc(f)}
        monkeypatch.setattr(sp, "catalog_entry", lambda market, e=entry: e)
        assert sp.main_tip("agent-foundation") == want
