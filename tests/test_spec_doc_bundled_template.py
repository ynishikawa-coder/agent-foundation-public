"""spec-doc に同梱の型が、ほかの repo に頼らずに起こす・検査する・止めるまで動くかを見る。

意図: 設計書の型を土台だけで使える。
課題: 型が 1 つの使う側の repo にだけ在り、付けない窓では設計書を起こせず封もできなかった。
原因: skill が型を持たず、型の検査がその repo の道具と置き場を直に読んでいた。
"""
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / "plugins/dev-flow/skills/spec-doc"
TEMPLATE = SKILL / "型"


def run(script, *args, cwd):
    return subprocess.run([sys.executable, "-B", str(script), *map(str, args)],
                          cwd=cwd, capture_output=True, text=True)


def new_case(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    case = repo / "docs" / "設計書" / "作り物"
    r = run(TEMPLATE / "gen_spec_case.py", case, "--from", TEMPLATE, cwd=repo)
    assert r.returncode == 0, r.stdout + r.stderr
    return repo, case


def fill_section6(case):
    """型の 15 番はそのまま使い、§6 の表に済みの行を 1 つだけ足す。"""
    ledger = next(case.glob("15_*.md"))
    text = ledger.read_text(encoding="utf-8")
    at = text.index("|---|---|---|---|", text.index("## 6. 決定照合")) + len("|---|---|---|---|")
    ledger.write_text(text[:at] + "\n| 作り物の決定 A | 強 | 1 | 関係なし |" + text[at:], encoding="utf-8")


def test_同梱の型はそのまま検査を通る(tmp_path):
    r = run(TEMPLATE / "check_spec_doc.py", TEMPLATE, cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr


def test_値の表が無い_repo_でも同梱の検査が呼ばれ_埋めていない案件は止まる(tmp_path):
    repo, case = new_case(tmp_path)
    fill_section6(case)
    r = run(SKILL / "seal.py", case, cwd=repo)
    out = r.stdout + r.stderr
    assert r.returncode == 1, out
    assert "決定照合 緑" in out, "型の 15 番をそのまま使い §6 だけ埋めた案件が照合を通らない"
    assert "✗BLOCK" in out, "同梱の検査まで届いていない"


def test_要件の_path_は案件の在る_repo_から解ける(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(TEMPLATE))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    import check_spec_doc
    repo, case = new_case(tmp_path)
    (repo / "docs" / "要件.md").write_text("作り物", encoding="utf-8")
    assert check_spec_doc._resolve_ref_exists(str(case), "docs/要件.md")
    assert not check_spec_doc._resolve_ref_exists(str(case), "docs/無い.md")
