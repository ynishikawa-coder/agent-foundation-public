"""spec-doc に同梱の型が、ほかの repo に頼らずに起こす・検査する・止めるまで動くかを見る。

意図: 設計書の型を土台だけで使える。
課題: 型が 1 つの使う側の repo にだけ在り、付けない窓では設計書を起こせず封もできなかった。
原因: skill が型を持たず、型の検査がその repo の道具と置き場を直に読んでいた。
"""
import json
import re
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


def load_checker(monkeypatch):
    monkeypatch.syspath_prepend(str(TEMPLATE))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    import check_spec_doc
    return check_spec_doc


def test_欄を埋めた後に残る文は_型の側の言葉で止まらない(tmp_path, monkeypatch):
    """型にもとから在る文が検査に当たると、どの案件も同じ所で止まる。"""
    checker = load_checker(monkeypatch)
    repo, case = new_case(tmp_path)
    for f in case.glob("[0-9][0-9]_*.md"):
        lines = f.read_text(encoding="utf-8").splitlines()
        for no, line in enumerate(lines, 1):
            following = lines[no] if no < len(lines) else ""
            if line.startswith("|") and re.match(r"^\|[\s|:-]+\|$", following):
                assert "〔" not in line, f"{f.name}:{no} 表の見出しに未記入の括弧"
        # 作業の状態の値は型が決めた語なので、括弧だけ外して残す
        filled = re.sub(r"〔(着手前)〕", r"\1", "\n".join(lines))
        filled = re.sub(r"〔[^〔〕]*〕", "作り物", filled)
        assert "〔" not in filled, f.name
        for word in checker.禁止語 + checker.スナップショット語 + checker.非正規状態語:
            assert word not in filled, f"{f.name} に {word}"
    # 括弧の説明に括弧そのものを使うと、埋めた後も未記入と数えられる
    assert not [f.name for f in case.glob("[0-9][0-9]_*.md") if "〔〕" in f.read_text(encoding="utf-8")]


def test_差し替えた旧決定は_値で見分ける(monkeypatch):
    checker = load_checker(monkeypatch)

    def found(*lines):
        return checker.has_superseded_decision({"15": list(lines)})

    label = "| supersedes（廃止した旧決定ID・軸B=SUPERSEDED の後継指定）"
    for value in ("なし", "`なし`", "なし。", "該当なし", "N/A", "—"):
        assert not found(f"{label}| {value} |"), value
    assert not found("> §1 の DEC と supersedes は**この設計書の中**の決定しか見ない。")
    assert not found("| 軸B ライフサイクル | `SUPERSEDED` | 別決定へ置換済（後継 DEC を指す・終端）| 対象外 |"), "語の説明の行"
    assert found(f"{label}| DEC-001 |")
    assert found(f"{label}| 旧い保存の決め |"), "読めない値は在る側へ倒す"
    assert found("| DEC-001 | 旧い決め | CONFIRMED | SUPERSEDED | 反映済 | Allowed |")
    assert found("- DEC-002 supersedes DEC-001")
    # 「無い」と読むのは語ちょうどだけ。括弧や後ろの字が付いた値・空は在る側
    for value in ("（DEC-000）", "(DEC-000)", "（旧 DEC-000 の保存方式を廃止）", "なし（DEC-000 は廃止）", "なし：旧い保存の決めを廃止",
                  "N/A（DEC-000 を差し替え）", "—（DEC-000）", "- DEC-000", "なし（新規の案件）", ""):
        assert found(f"{label}| {value} |"), value
    assert found("| 旧決定（supersedes） | DEC-000 |")
    assert found("- supersedes：D-12") and found("- supersedes：旧い保存の決め")
    assert not found("- supersedes：なし")
    assert found("| D-12 | 旧い保存 | CONFIRMED | SUPERSEDED |"), "1 文字の接頭の id"
    assert found("- 申請の画面: D-12 の旧締め順を supersede する")
    # 記号や番号の書き方が違っても値で読む
    for line in ("1. supersedes：旧い保存の決め", "supersedes：旧い保存の決め", "- 旧決定（supersedes）：旧い保存の決め",
                 "- ライフサイクル(軸B)：SUPERSEDED（後継 DEC-002）", "- D-12：SUPERSEDED"):
        assert found(line), line
    for line in ("- D-12 と矛盾しない。D-12 を supersede しない", "- 上流の決定 D-12 は supersedes の対象でない"):
        assert not found(line), line


def test_封が覆すと読む行は_検査も差し替えと読む(monkeypatch):
    """§6 の読み方が封と検査で違うと、覆した決定が旧い意味の検査なしで封を通る。"""
    checker = load_checker(monkeypatch)
    monkeypatch.syspath_prepend(str(SKILL))
    import seal
    assert seal.rows_of is checker.rows_of and seal.section6 is checker.section6

    def section(*rows):
        return ["# 15", "## 6. 決定照合", *rows, "## 7. 次"]

    def table(head, row):
        return [head, "|" + "---|" * (head.count("|") - 1), row]

    overturned = [
        ["- DEC-000 旧い CSV 保存：覆す"], ["- DEC-000 旧い CSV 保存: 覆す＝墓標へ"], ["- DEC-000 旧い CSV 保存 -> 覆す"],
        ["1. DEC-000 旧い CSV 保存 → 覆す"], ["1. DEC-000 旧い CSV 保存：覆す（理由: 量が増えた）"],
        ["- DEC-000 旧い CSV 保存 → 覆す（理由: 画面 → 台帳へ移す）"], ["- 覆す"],
        table("| 決定 | 扱い | 備考 |", "| DEC-000 旧い CSV 保存 | 覆す＝墓標へ | 量が増えた |"),
        table("| 決定 | 強さ | 段 | 扱い（直した／覆す＝墓標へ／関係なし）|", "| 旧い CSV 保存 | 強 | 1 | 覆す |"),
    ]
    for rows in overturned:
        lines = section(*rows)
        looks = [look for _, _, look in seal.rows_of(seal.section6(lines))[0]]
        assert looks and all(map(seal.settled, looks)), rows
        assert checker.has_superseded_decision({"15_台帳.md": lines}), rows
    for rows in (["- DEC-000 旧い CSV 保存：関係なし"], ["- 旧い保存を覆す案 → 関係なし"],
                 table("| 決定 | 扱い | 備考 |", "| DEC-000 | 直した | 覆す案も在った |")):
        assert checker.has_superseded_decision({"15_台帳.md": section(*rows)}) is None, rows


def test_型そのままには_差し替えが無い(monkeypatch):
    checker = load_checker(monkeypatch)
    docs = {f.name: re.sub(r"〔[^〔〕]*〕", "なし", f.read_text(encoding="utf-8")).splitlines()
            for f in TEMPLATE.glob("[0-9][0-9]_*.md")}
    assert checker.has_superseded_decision(docs) is None


def test_台帳へ足す例は_引用符の在る行でも読める_JSON(monkeypatch, capsys):
    checker = load_checker(monkeypatch)
    checker.scan_pattern("作り物の検査", "語", ["当たり"], "", {"18_作り物.md": ['> "当たり" の行']},
                         ["18_作り物.md"], [], set(), False)
    line = next(ln for ln in capsys.readouterr().out.splitlines() if "追記(例)" in ln)
    assert json.loads(line[line.index("{"):])["match"] == '> "当たり" の行'
