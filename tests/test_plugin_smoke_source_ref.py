"""job plugin-smoke が目録の出所を枝の名でなく PR の先端の SHA で渡すか（注入の試験）。

前の形: `--source "${SRC_REPO}#${SRC_REF}"`（SRC_REF＝github.head_ref）。claude は ref が英数字と `/._+@-` の外の字
（日本語など）を含むと、入れた plugin の commit を台帳 installed_plugins.json に書かず（version unknown）、
日本語の枝の名の PR は plugin-smoke が赤になった（窓ごとに英語の名で枝を立て直していた）。
今の形: 出所の ref は `--expect-sha` と同じ PR の先端の SHA（名に頼らない）。入る commit と照らす commit が 1 つの値。
"""
import re

from test_plugin_smoke_merged_tree import CI, _key, steps

HEAD = "${{ github.event.pull_request.head.sha || github.sha }}"


def problems(yml: str) -> list[str]:
    smoke = [s for s in steps(yml) if "plugin_smoke.py" in (_key(s, "run") or "")]
    if not smoke:
        return ["GitHub から入れる試験の step が無い"]
    step, run = smoke[0], _key(smoke[0], "run")
    env = dict(re.findall(r"(?m)^\s+([A-Z_]+):\s*(.+?)\s*$", step.split("\n        run:", 1)[0]))
    src = re.search(r'--source\s+"?\$\{(\w+)\}#\$\{(\w+)\}"?', run)
    sha = re.search(r'--expect-sha\s+"?\$\{(\w+)\}"?', run)
    bad = []
    if not src:
        return ["--source が <repo>#<ref> の形で env の値を渡していない"]
    if env.get(src.group(2)) != HEAD:
        bad.append(f"--source の ref が PR の先端の SHA でない（{src.group(2)}: {env.get(src.group(2))}）。"
                   "枝の名を渡すと日本語などの名で入った commit が台帳に書かれない")
    if not sha or sha.group(1) != src.group(2):
        bad.append("--source の ref と --expect-sha が同じ 1 つの値でない（入る commit と照らす commit が離れる）")
    return bad


def test_出所は_PR_の先端の_SHA_で渡す():
    assert problems(CI.read_text(encoding="utf-8")) == []


def test_注入_前の形_枝の名を出所に渡すと赤():
    yml = CI.read_text(encoding="utf-8")
    bad = (yml.replace("          SRC_SHA: " + HEAD, "          SRC_REF: ${{ github.head_ref || github.ref_name }}\n          SRC_SHA: " + HEAD, 1)
           .replace('--source "${SRC_REPO}#${SRC_SHA}"', '--source "${SRC_REPO}#${SRC_REF}"', 1))
    assert bad != yml
    assert any("PR の先端の SHA でない" in p for p in problems(bad))


def test_注入_照らす_SHA_を別の値にすると赤():
    yml = CI.read_text(encoding="utf-8")
    bad = (yml.replace("          SRC_SHA: " + HEAD, "          SRC_SHA: " + HEAD + "\n          OTHER: ${{ github.sha }}", 1)
           .replace('--expect-sha "${SRC_SHA}"', '--expect-sha "${OTHER}"', 1))
    assert bad != yml
    assert any("同じ 1 つの値でない" in p for p in problems(bad))
