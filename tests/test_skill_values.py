"""値の表（config/skill-values.json）の読み方が 1 本（skill-values/）で、知らない鍵・畳んだ鍵・型の違う値を黙って捨てないかを見る。

注入の試験: 写しを戻す（道具が自分で表を探す・読み口の写しを置く）・畳んだ鍵を置く・知らない鍵を置く・型を違える、を
わざと入れると赤（道具は止まる。guard は問題の鍵だけ既定で動く）。入力は全部作り物。
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "skill-values"
PLUGINS = ROOT / "plugins"
SCHEMA = json.loads((SOURCE / "schema.json").read_text(encoding="utf-8"))
SV = SOURCE / "skill_values.py"
GUARD = PLUGINS / "guard" / "scripts" / "guard.py"
CHECK = PLUGINS / "docs-kit" / "skills" / "qa-html" / "check.mjs"
CODEX = PLUGINS / "dev-flow" / "skills" / "codex" / "codex_pack.py"
RENDER = PLUGINS / "docs-kit" / "skills" / "make-deck" / "scripts" / "render_prompt.py"
GOOD_PAGE = ROOT / "tests" / "docs_kit" / "good.json"
sys.path.insert(0, str(SOURCE))
import skill_values as SVM  # noqa: E402  型の名の正本（TYPES）を写さず読む

needs_node = pytest.mark.skipif(not shutil.which("node"), reason="node が無い（qa-html の検査は node で動く）")


def clean_env(**extra):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("AF_", "SKILL_VALUES", "CLAUDE_PROJECT_DIR"))}
    e["PYTHONDONTWRITEBYTECODE"] = "1"
    e.update(extra)
    return e


def make_repo(tmp_path, table):
    r = tmp_path / "repo"
    (r / "config").mkdir(parents=True)
    (r / "sub" / "deep").mkdir(parents=True)
    (r / "tools").mkdir()
    (r / "tools" / "calc.py").write_text("X = 1\n", encoding="utf-8")
    (r / "config" / "skill-values.json").write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=r, check=True)
    return r


def sv(*args, cwd=None, env=None):
    return subprocess.run([sys.executable, str(SV), *args], cwd=cwd, env=env or clean_env(),
                          capture_output=True, text=True)


# ── 正本は 1 つ: 各 plugin の lib/ は symlink・道具は自分で表を探さない ──
USERS = ("checker", "docs-kit", "dev-flow", "guard")   # 値の表を道具が読む plugin


@pytest.mark.parametrize("plugin", USERS)
@pytest.mark.parametrize("name", ["skill_values.py", "schema.json"])
def test_plugin_の読み口は正本への_symlink(plugin, name):
    p = PLUGINS / plugin / "lib" / name
    assert p.is_symlink(), f"{p.relative_to(ROOT)} が写し（正本 skill-values/{name} への symlink にする）"
    assert p.resolve() == (SOURCE / name).resolve()


LITERAL = re.compile(r"""["']skill-values\.json["']""")


def code_files():
    """used_texts を通さない: 表の path の字を読んでよい唯一の所＝lib/ の読み口（正本への symlink）を丸ごと外し、.js も見る。"""
    for p in PLUGINS.rglob("*"):
        if p.suffix in (".py", ".mjs", ".js") and p.is_file() and "lib" not in p.relative_to(PLUGINS).parts:
            yield p


def test_道具は表を自分で探さない_読み口の写しも置かない():
    bad = [str(p.relative_to(ROOT)) for p in code_files()
           if p.name == "skill_values.py" or LITERAL.search(p.read_text(encoding="utf-8"))]
    assert bad == [], f"値の表を自分で探す・読む写し（lib/skill_values.py を使う）: {bad}"


def test_写しを戻すと照らしが赤になる(tmp_path):
    """注入: make-deck に前の読み口の写しを戻す・道具に表の path を書く → 上の照らしが拾う。"""
    copy = tmp_path / "skill_values.py"
    copy.write_text('REL_PATH = os.path.join("config", "skill-values.json")\n', encoding="utf-8")
    assert copy.name == "skill_values.py" and LITERAL.search(copy.read_text(encoding="utf-8"))


def test_鍵の一覧の型は決まった物だけ():
    def walk(where, keys):
        for k, raw in keys.items():
            spec = {"type": raw} if isinstance(raw, str) else raw
            assert spec["type"] in SVM.TYPES, f"{where}.{k}"
            if "keys" in spec:
                walk(f"{where}.{k}", spec["keys"])
    for plugin, sec in SCHEMA["sections"].items():
        walk(plugin, sec.get("keys", {}))
        for skill, sk in sec.get("skills", {}).items():
            walk(f"{plugin}.{skill}", sk.get("keys", {}))
            assert (PLUGINS / plugin / "skills" / skill / "SKILL.md").is_file(), f"{plugin}.{skill} の skill が無い"


def test_鍵の一覧に全部の_plugin_と_skill_がある():
    for d in PLUGINS.iterdir():
        if (d / ".claude-plugin" / "plugin.json").is_file():
            assert d.name in SCHEMA["sections"], f"plugin {d.name} の欄が鍵の一覧に無い"
            if "keys" in SCHEMA["sections"][d.name]:
                continue   # 欄の直下に鍵を持つ plugin（guard）
            for s in (d / "skills").glob("*/SKILL.md") if (d / "skills").is_dir() else []:
                assert s.parent.name in SCHEMA["sections"][d.name].get("skills", {}), f"{d.name}.{s.parent.name} が無い"


# ── SKILL.md の鍵の表と鍵の一覧が食い違わない ──
def table_keys(text):
    m = re.search(r"^## (?:repo ごとの値|値の表).*?(?=^## )", text, re.S | re.M)
    out = set()
    for line in (m.group(0) if m else "").splitlines():
        if line.startswith("| `"):
            out |= set(re.findall(r"`([A-Za-z0-9_.\-*]+)`", line.split("|")[1]))
    return out


def skill_specs():
    for plugin, sec in SCHEMA["sections"].items():
        for skill, sk in sec.get("skills", {}).items():
            yield plugin, skill, sk.get("keys", {})


@pytest.mark.parametrize("plugin,skill,keys", list(skill_specs()), ids=lambda x: x if isinstance(x, str) else "")
def test_SKILL_md_の鍵は鍵の一覧と同じ(plugin, skill, keys):
    text = (PLUGINS / plugin / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    for tok in table_keys(text):
        parts = tok.rstrip(".*").split(".")
        if parts[0] == "common":
            assert parts[1] in SCHEMA["sections"]["common"]["keys"], f"{plugin}.{skill}: {tok} が鍵の一覧に無い"
            continue
        if parts[:2] == [plugin, skill]:
            parts = parts[2:]
        assert parts[0] in keys, f"{plugin}.{skill}: SKILL.md の鍵 {tok} が鍵の一覧（skill-values/schema.json）に無い"
    for k in keys:
        assert re.search(r"`(?:[\w.\-]+\.)?%s(?:\.\*)?`" % re.escape(k), text), \
            f"{plugin}.{skill}: 鍵の一覧の {k} を SKILL.md が書いていない"


def test_common_の鍵はどれかの_SKILL_md_が使う():
    texts = "\n".join(p.read_text(encoding="utf-8") for p in PLUGINS.glob("*/skills/*/SKILL.md"))
    for k in SCHEMA["sections"]["common"]["keys"]:
        assert f"common.{k}" in texts, f"common.{k} を使う skill が無い"


# ── 照らし（1 本の口） ──
def test_表が無い_鍵が無い_空なら問題なし(tmp_path):
    r = make_repo(tmp_path, {"docs-kit": {"make-deck": {"accent": ""}, "qa-html": {"limits": ""}}, "guard": {"unattended_env": ""},
                             "dev-flow": {"codex": {"self_allow": "", "pack_dir": []}}})   # 型の違う空も既定で動く
    res = sv("check", cwd=r / "sub")
    assert res.returncode == 0, res.stderr
    empty = tmp_path / "empty"
    empty.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=empty, check=True)
    assert sv("check", cwd=empty).returncode == 0


def test_repo_自身の欄と注は照らさない(tmp_path):
    r = make_repo(tmp_path, {"_readme": "注", "説明": "x", "gate": {"terms": []},
                             "javis": {"x": {"y": 1}}, "docs-kit": {"_readme": "注", "qa-html": {"_note": 1}}})
    assert sv("check", cwd=r).returncode == 0


@pytest.mark.parametrize("table,word", [
    ({"dev-flow": {"register-rule": {"agents_table": []}}}, "dev-flow.register-rule は畳んだ欄"),
    ({"dev-flow": {"codex": {"pack_dri": "x"}}}, "dev-flow.codex.pack_dri は知らない鍵"),
    ({"docs-kit": {"qa-htm": {}}}, "docs-kit.qa-htm は知らない skill の欄"),
    ({"guard": {"state_dir": 60}}, "guard.state_dir の型が違う"),
    ({"guard": {"context_limt": 1}}, "guard.context_limt は知らない鍵"),
    ({"docs-kit": {"qa-html": {"customer": {"check_cmmd": "x"}}}}, "docs-kit.qa-html.customer.check_cmmd は知らない鍵"),
    ({"common": {"save_dir": ["a"]}}, "common.save_dir の型が違う"),
    ({"common": {"rules": {"no_confirm": "x"}}}, "common.rules は畳んだ鍵"),          # 束 B（PR #43）で畳んだ写し
    ({"dev-flow": {"verify": {"code_done_rule": "x"}}}, "dev-flow.verify.code_done_rule は畳んだ鍵"),
    ({"dev-flow": {"codex": {"task_rule": "x"}}}, "dev-flow.codex.task_rule は畳んだ鍵"),          # 原因の台帳へ移した（#36）
    ({"dev-flow": {"preimpl-cleanup": {"cleanup_followup": "x"}}}, "dev-flow.preimpl-cleanup は畳んだ欄"),
    ({"guard": {"ask_question_max_chars": 60}}, "guard.ask_question_max_chars は畳んだ鍵"),
])
def test_知らない鍵_畳んだ鍵_型違いを名指しする(tmp_path, table, word):
    r = make_repo(tmp_path, table)
    res = sv("check", cwd=r / "sub" / "deep")
    assert res.returncode == 1 and word in res.stderr, res.stderr


def test_壊れた表は名指しする(tmp_path):
    r = make_repo(tmp_path, {})
    (r / "config" / "skill-values.json").write_text("{", encoding="utf-8")
    res = sv("section", "guard", cwd=r)
    assert res.returncode == 2 and "JSON として読めない" in res.stderr


def test_探し方は_values_と_SKILL_VALUES_と起点の順(tmp_path):
    r = make_repo(tmp_path, {"guard": {"state_dir": "5"}})
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"guard": {"state_dir": "7"}}), encoding="utf-8")
    get = lambda *a, **kw: sv("get", "guard", "state_dir", *a, **kw).stdout.strip()  # noqa: E731
    assert get(cwd=r / "sub") == "5"                                           # 今の dir から上へ（repo の根で止まる）
    assert get(cwd=tmp_path, env=clean_env(CLAUDE_PROJECT_DIR=str(r))) == "5"  # 窓の repo
    assert get(cwd=r, env=clean_env(SKILL_VALUES=str(other))) == "7"
    assert get("--values", str(other), cwd=r) == "7"
    missing = sv("get", "guard", "state_dir", "--values", str(tmp_path / "nai.json"), cwd=r)
    assert missing.returncode == 2 and "表の file が無い" in missing.stderr     # 渡した path が無いのを黙って既定にしない


# ── 3 つの道具が同じ表を同じ探し方で見つけ、同じ問題で止まる ──
BAD_EVERYWHERE = {
    "guard": {"context_limt": 1},
    "dev-flow": {"codex": {"self_allow": ["tools/*"], "pack_dri": "x"}},
    "docs-kit": {"qa-html": {"limitz": {}}, "make-deck": {"acent": "#000000"}},
}


@needs_node
def test_qa_html_の検査は知らない鍵で赤(tmp_path):
    r = make_repo(tmp_path, BAD_EVERYWHERE)
    res = subprocess.run(["node", str(CHECK), str(GOOD_PAGE), "--json"], cwd=r / "sub", env=clean_env(),
                         capture_output=True, text=True)
    out = json.loads(res.stdout)
    assert res.returncode == 1 and any("docs-kit.qa-html.limitz は知らない鍵" in x for x in out["red"]), out["red"]


@needs_node
def test_qa_html_の検査は_limits_why_の知らない鍵でも赤(tmp_path):
    r = make_repo(tmp_path, {"docs-kit": {"qa-html": {"why": {"onse": "x"}, "limits": {"clips": "3"}}}})
    res = subprocess.run(["node", str(CHECK), str(GOOD_PAGE), "--json"], cwd=r, env=clean_env(),
                         capture_output=True, text=True)
    red = json.loads(res.stdout)["red"]
    assert any("docs-kit.qa-html.why.onse は知らない鍵" in x for x in red), red
    assert any("docs-kit.qa-html.limits.clips の型が違う" in x for x in red), red


@needs_node
def test_qa_html_の検査は畳んだ鍵_questions_per_page_を赤にせず使わない(tmp_path):
    # 壊れる（1 段目・CONTRIBUTING.md §8）: 使う側の会社の表に古い鍵が残っていても赤にしない。上限としても効かない（3 問のページが緑）
    r = make_repo(tmp_path, {"docs-kit": {"qa-html": {"limits": {"questions_per_page": 1}}}})
    res = subprocess.run(["node", str(CHECK), str(GOOD_PAGE), "--json"], cwd=r / "sub", env=clean_env(),
                         capture_output=True, text=True)
    out = json.loads(res.stdout)
    assert res.returncode == 0 and out["red"] == [], out["red"]
    assert len(out["questions"]) > 1
    assert any("docs-kit.qa-html.limits.questions_per_page は畳んだ鍵" in x for x in out["warn"]), out["warn"]


def test_畳んだ鍵_questions_per_page_は古い形として_olds_が名指す(tmp_path):
    # 使う側の main に残る古い鍵を kaku.py olds が名指し、消せば 0（2 段目の確かめに使う出力）
    kaku = PLUGINS / "core" / "scripts" / "kaku.py"
    g = lambda r, *a: subprocess.run(["git", "-C", str(r), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a],  # noqa: E731
                                     capture_output=True, check=True)
    def olds(table):
        r = make_repo(tmp_path / str(len(list(tmp_path.iterdir()))), table)
        for a in (["add", "-A"], ["commit", "-q", "-m", "x"], ["update-ref", "refs/remotes/origin/main", "HEAD"]):
            g(r, *a)
        return subprocess.run([sys.executable, str(kaku), "olds", str(r)], capture_output=True, text=True, env=clean_env())
    old = olds({"docs-kit": {"qa-html": {"limits": {"questions_per_page": 12, "clips": 3}}}})
    assert old.returncode == 1 and "qa-html-questions-per-page" in old.stdout, old.stdout + old.stderr
    new = olds({"docs-kit": {"qa-html": {"limits": {"clips": 3}}}})
    assert new.returncode == 0 and "古い形 0" in new.stdout, new.stdout + new.stderr


@needs_node
def test_qa_html_の検査は13問以上の1枚を赤にしない(tmp_path):
    # 1 回に送る問いは数にかかわらず 1 枚（前の上限 12 問を超えても赤にしない）。まとまりの並びと 1 行は崩さずに増やす
    page = json.loads(GOOD_PAGE.read_text(encoding="utf-8"))
    qs = []
    for j, base in enumerate(page["questions"]):
        for i in range(5 if j == 0 else 4):
            q = json.loads(json.dumps(base))
            q["key"] = f"{base['key']}_{i}"
            if i:
                q.pop("glead", None)
            qs.append(q)
    page["questions"] = qs
    big = tmp_path / "big.json"
    big.write_text(json.dumps(page, ensure_ascii=False), encoding="utf-8")
    res = subprocess.run(["node", str(CHECK), str(big), "--json"], cwd=tmp_path, env=clean_env(),
                         capture_output=True, text=True)
    out = json.loads(res.stdout)
    assert len(out["questions"]) == 13
    assert res.returncode == 0 and out["red"] == [], out["red"]


@needs_node
def test_qa_html_の検査は正しい表なら緑(tmp_path):
    r = make_repo(tmp_path, {"docs-kit": {"qa-html": {"why": {"once": "この月だけの事を確かめます"}}}})
    res = subprocess.run(["node", str(CHECK), str(GOOD_PAGE)], cwd=r / "sub", env=clean_env(),
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stdout + res.stderr


def test_codex_pack_は知らない鍵で中止(tmp_path):
    r = make_repo(tmp_path, BAD_EVERYWHERE)
    res = subprocess.run([sys.executable, str(CODEX), "--task", "t1", "--purpose", "p", "--scope", "s", "--done", "d",
                          "--file", "tools/calc.py", "--out-dir", str(tmp_path / "out"), "--today", "2026-11-11"],
                         cwd=r / "sub", env=clean_env(), capture_output=True, text=True)
    assert res.returncode == 1 and "dev-flow.codex.pack_dri は知らない鍵" in res.stderr, res.stderr
    assert not (tmp_path / "out").exists()


def test_make_deck_は知らない鍵で止まる(tmp_path):
    r = make_repo(tmp_path, BAD_EVERYWHERE)
    thin = tmp_path / "case.json"
    thin.write_text('{"対象": "x"}', encoding="utf-8")   # スロットが欠け、会社の既定の見本を引きに行く
    res = subprocess.run([sys.executable, str(RENDER), "render", "--values", str(thin)],
                         cwd=r / "sub", env=clean_env(), capture_output=True, text=True)
    assert res.returncode == 2 and "docs-kit.make-deck.acent は知らない鍵" in res.stderr, res.stderr


def test_guard_は問題の鍵だけ既定で動き守りを止めない(tmp_path, monkeypatch):
    r = make_repo(tmp_path, {"guard": {"unattended_env": "多い", "state_dir": "/x", "nazo": 1}})
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(r))
    monkeypatch.delenv("SKILL_VALUES", raising=False)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)   # plugin の置き場に __pycache__ を作らない
    sys.path.insert(0, str(GUARD.parent))
    try:
        import guard_common as G
        v = G.values({})
    finally:
        sys.path.remove(str(GUARD.parent))
    assert v["unattended_env"] == SCHEMA["sections"]["guard"]["keys"]["unattended_env"]["default"]
    assert v["state_dir"] == "/x"
    assert "nazo" not in v
