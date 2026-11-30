"""目録の出所の ref が commit の SHA の時、先端はその SHA（出所の main と比べて「古い」と取り違えない）。

意図: plugin-smoke は PR の先端を `marketplace add <repo>#<SHA>` で入れる（枝の名は日本語などで claude が commit を
      台帳に書かないので SHA を渡す）。その窓の見張り（起動の hook）と入口（scripts/setup_plugins.py）は、入った版を
      PR の先端と比べる。
課題: source_tip は ref を枝の名だと決めつけ `refs/heads/<ref>` を出所に聞き、SHA の枝は無いので黙って main の先端を
      返した。plugins/ を触る PR では窓が自分を「古い」と見て、main の核を差し込み main の版を入れ直した。
原因: ref の類（枝・SHA）を分けずに 1 つの引き方（refs/heads/）で読んでいた。
解決: SHA の ref は動かないので、それ自身を先端として返す（出所に聞かない）。SHA でない ref は今までどおり出所に聞く。
"""
from __future__ import annotations

import importlib.util
import inspect
import shutil
import subprocess

import pytest

from test_core_plugin import Foundation, _commit, kaku
from test_setup_plugins import ROOT

PR_TIP = "1" * 40


def _loc(f: Foundation) -> str:
    return str(f.home / ".claude" / "plugins" / "marketplaces" / "agent-foundation")


def _setup_plugins():
    spec = importlib.util.spec_from_file_location("setup_plugins_under_test", ROOT / "scripts" / "setup_plugins.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_SHA_の_ref_はその_SHA_が先端で出所の_main_に寄らない(tmp_path):
    f = Foundation(tmp_path)
    f.install()
    main_now = _commit(f.work, {"plugins/core/核.md": "核 2\n"}, "main が進む")
    assert kaku.source_tip(_loc(f), PR_TIP) == PR_TIP
    assert kaku.source_tip(_loc(f), "a" * 64) == "a" * 64
    assert kaku.source_tip(_loc(f), "main") == main_now


def test_SHA_の_ref_は出所に聞かない_出所が無くても答える(tmp_path):
    f = Foundation(tmp_path)
    f.install()
    shutil.rmtree(f.remote)
    assert kaku.source_tip(_loc(f), PR_TIP) == PR_TIP
    with pytest.raises(kaku.Incomparable):
        kaku.source_tip(_loc(f), "main")


@pytest.mark.parametrize("ref", ["1" * 39, "1" * 41, "G" * 40, "claude/20261130-日本語の枝"])
def test_SHA_でない_ref_は今までどおり出所の枝を聞く(tmp_path, ref):
    f = Foundation(tmp_path)
    f.install()
    main_now = subprocess.run(["git", "-C", str(f.work), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    assert kaku.source_tip(_loc(f), ref) == main_now


def test_入口の_main_tip_も同じ口で_SHA_の目録は_SHA_と比べる(tmp_path, monkeypatch):
    f = Foundation(tmp_path)
    f.install()
    _commit(f.work, {"plugins/core/核.md": "核 2\n"}, "main が進む")
    sp = _setup_plugins()
    entry = {"source": {"source": "github", "repo": kaku.UPSTREAM, "ref": PR_TIP}, "installLocation": _loc(f)}
    monkeypatch.setattr(sp, "ROOT", _loc(f))
    monkeypatch.setattr(sp, "catalog_entry", lambda market: entry)
    monkeypatch.setattr(sp, "root_is_clone", lambda market: True)
    assert sp.main_tip("agent-foundation") == PR_TIP


def test_注入_SHA_の口を外すと_main_の先端を返して赤(tmp_path, monkeypatch):
    f = Foundation(tmp_path)
    f.install()
    main_now = _commit(f.work, {"plugins/core/核.md": "核 2\n"}, "main が進む")
    body = inspect.getsource(kaku.source_tip)
    old = '    if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", ref):\n        return ref\n'
    assert body.count(old) == 1
    ns = dict(vars(kaku))
    exec(body.replace(old, ""), ns)
    assert ns["source_tip"](_loc(f), PR_TIP) == main_now != PR_TIP
