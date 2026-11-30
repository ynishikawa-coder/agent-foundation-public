"""浅い目録の clone では、先端に無い差し込みの file が畳まれたか（消した commit が在るか）を、歴史を足して確かめる。

意図: 畳まれた差し込みの file の判じが確かめた事だけで決まり、分からない時は分からないと言う。
課題: 目録の clone が浅い（先端だけ）と、消した commit が見えず、畳まれた file を「読めなかった」とだけ言い、
      畳まれたかを確かめられなかった事を言わなかった。歴史が全部在る clone も、--depth=1 で 1 つ取ると浅く変わっていた。
原因: 消した commit の有る無しを、clone に今在る歴史だけで答えていた（浅い時の「分からない」を「無い」と同じに読んだ）。
解決: 浅い時は歴史を足して問う。足せない時は「分からない」（入っている版の本文で差し込む安全な側＋確かめられなかったと名指す）。
      歴史が全部在る clone へは --depth を付けずに取る（浅くしない）。
"""
from __future__ import annotations

import shutil
import subprocess

from test_core_plugin import PLUGIN, Foundation, _commit, _git, kaku


def _shallow(tmp_path, monkeypatch, drop: str):
    """出所: 核と振る舞いの既定を置き、drop を畳み、その後に 3 つ進む。目録の clone は先端だけ（--depth=1）。"""
    f = Foundation(tmp_path)
    _commit(f.work, {f"plugins/core/{p.name}": f"{p.name} の先端の本文\n" for p in kaku.injected()}, "核と振る舞いの既定")
    _git(f.work, "rm", "-q", f"plugins/core/{drop}")
    _git(f.work, "commit", "-q", "-m", f"{drop} を畳む")
    _git(f.work, "push", "-q", "origin", "HEAD:main")
    for i in range(3):
        tip = _commit(f.work, {"docs/a.md": f"{i}\n"}, f"main が進む {i}")
    loc = tmp_path / "catalog"
    subprocess.run(["git", "clone", "-q", "--depth=1", f"file://{f.remote}", str(loc)], check=True, capture_output=True)
    monkeypatch.setattr(kaku, "catalog_source", lambda: ({"installLocation": str(loc)}, None))
    return f, loc, tip


def test_浅い_clone_でも歴史を足して畳まれたと確かめる(tmp_path, monkeypatch):
    head, gone = (p.name for p in kaku.injected())
    _, loc, tip = _shallow(tmp_path, monkeypatch, gone)
    texts = kaku.tip_texts(tip)
    assert texts[gone] == kaku.TIP_GONE and not texts.unsure
    assert kaku.unreadable_tip_text(texts) == ""


def test_浅い_clone_で歴史を足せない時は分からないと言い_入っている版の本文で差し込む(tmp_path, monkeypatch):
    """受け入れ 2: 浅い clone の作り物・出所に届かない → 「分からない」と扱い、安全な側（入っている版の本文）へ倒す。"""
    head, gone = (p.name for p in kaku.injected())
    f, loc, tip = _shallow(tmp_path, monkeypatch, gone)
    shutil.rmtree(f.remote)
    texts = kaku.tip_texts(tip)
    assert texts[gone] is None and texts.unsure == {gone}   # 畳まれたとも読めないだけとも言い切らない
    installed = (PLUGIN / gone).read_text(encoding="utf-8")
    assert installed.splitlines()[0] in kaku.inject_text(texts) and kaku.TIP_GONE not in kaku.inject_text(texts)
    note = kaku.unreadable_tip_text(texts)
    assert f"main の先端に {gone} が無い" in note and "畳まれたかを確かめられなかった" in note
    assert "入っている版の本文で差し込んだ" in note
    told = kaku.changed_core_text(tip, texts, kaku.seen_digests({head: texts[head], gone: "前の本文\n"}))
    assert "畳まれたかを確かめられなかった" in told and f"{gone} は畳まれた" not in told


def test_歴史が全部在る_clone_は先端を取っても浅くならない(tmp_path, monkeypatch):
    f = Foundation(tmp_path)
    f.install()
    loc = f.home / ".claude" / "plugins" / "marketplaces" / "agent-foundation"
    assert _git(loc, "rev-parse", "--is-shallow-repository") == "false"
    main_now = _commit(f.work, {"plugins/core/核.md": "核 2\n"}, "main が進む")
    monkeypatch.setenv("HOME", str(f.home))
    assert kaku.freshness()["main"] == main_now
    assert _git(loc, "cat-file", "-t", main_now) == "commit"
    assert _git(loc, "rev-parse", "--is-shallow-repository") == "false"
