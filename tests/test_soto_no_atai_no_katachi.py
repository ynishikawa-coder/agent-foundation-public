"""外から読む値の形ごとの意味（オーナー同意待ち 2026-11-30・原因の台帳 54）。

正本は細目 §3「誤った物が入れない」の 1 行: 外から値を読む所は、返る形（値が有る・null・欄が無い・空）ごとの意味を
読む前に決め、決めていない形は推し量らず止めて人に回す。チェック役（review-pr）の点 12 はその行を名で指し
（4 つの形を写さない）、1 回目の判定で決めていない形を全部挙げる。

ここでは指しを解いて照らす: review-pr が指す名の行が細目 §3 に在り、その行が 4 つの形を名指して止まると言う事。
正本の行が消える・名が変わる・形が欠ける・review-pr が指しを失う・形を写す、をわざと入れると赤になる。
文の照らしは短い鍵（推し量らず・止ま・人に回す／1 回目・挙げる）だけで、鍵の間の言い直しでは赤にならない。
鍵そのものを言い換える時は、この試験の鍵も同じ PR で直す。
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SAIMOKU_3 = ROOT / "plugins" / "core" / "細目" / "03-直すは根治.md"
REVIEW = ROOT / "plugins" / "checker" / "skills" / "review-pr" / "SKILL.md"

SHAPES = ("値が有る", "null", "欄が無い", "空")
POINTER = re.compile(r"細目 §3「([^」]+)」の 4 つの形")


def _bullet(saimoku: str, name: str):
    """細目の `- **<name>** — …` の行（字下げは問わない）。無ければ None。"""
    for line in saimoku.splitlines():
        m = re.match(r"\s*- \*\*(.+?)\*\* — (.*)", line)
        if m and m.group(1) == name:
            return m.group(2)
    return None


def _point12(review: str):
    rows = [ln for ln in review.splitlines() if ln.startswith("| 12 ")]
    return rows[0] if len(rows) == 1 else None


def problems(saimoku: str, review: str) -> list[str]:
    out = []
    row = _point12(review)
    if row is None:
        return ["review-pr に点 12 の行が 1 つでない"]
    names = set(POINTER.findall(row))
    if len(names) != 1:
        return [f"点 12 が細目 §3 の 1 つの行を名で指していない: {sorted(names)}"]
    name = names.pop()
    if not re.search(r"1 回目.*挙げる", row):
        out.append("点 12 に、1 回目の判定で決めていない形を全部挙げる形が無い")
    copied = [s for s in SHAPES if s != "空" and s in row]
    if copied:
        out.append(f"点 12 が正本の形を写している: {copied}")
    body = _bullet(saimoku, name)
    if body is None:
        return out + [f"指す先の行「{name}」が細目 §3 に無い"]
    m = re.search(r"外から値を読む所.*?決める: (.*?)の 4 つ。", body)
    if not m:
        return out + [f"「{name}」の行が外から読む値の形ごとの意味を読む前に決めると言わない"]
    named = re.findall(r"`([^`]+)`", m.group(1))
    if tuple(named) != SHAPES:
        out.append(f"「{name}」の行の形が 4 つ揃わない: {named}")
    rest = body[m.end():]
    if not re.search(r"決めていない形.*推し量らず.*止ま.*人に回す", rest):
        out.append(f"「{name}」の行が、決めていない形は推し量らず止めて人に回すと言わない")
    return out


def _texts():
    return SAIMOKU_3.read_text(encoding="utf-8"), REVIEW.read_text(encoding="utf-8")


def test_今の正本と指しがつながる():
    assert problems(*_texts()) == []


def test_正本の行は細目に_1_か所だけ():
    from saimoku import 全文
    hits = [ln for ln in 全文().splitlines() if "外から値を読む所" in ln]
    assert len(hits) == 1, hits


def _swap(text, old, new):
    assert old in text, old
    return text.replace(old, new)


S, R = _texts()
INJECT = [
    ("正本の行が消える", lambda s, r: ("\n".join(l for l in s.splitlines() if "**誤った物が入れない**" not in l), r)),
    ("正本の名が変わる", lambda s, r: (_swap(s, "**誤った物が入れない**", "**誤りを入れない**"), r)),
    ("形が 1 つ欠ける", lambda s, r: (_swap(s, "・`欄が無い`", ""), r)),
    ("止まる文が消える", lambda s, r: (_swap(s, "推し量らず既定で止まり人に回す", "既定の値で進む"), r)),
    ("読む前に決める文が消える", lambda s, r: (_swap(s, "外から値を読む所", "外の値"), r)),
    ("点 12 が指しを失う", lambda s, r: (s, r.replace("細目 §3「誤った物が入れない」の 4 つの形", "4 つの形"))),
    ("点 12 が 1 回目に全部挙げない", lambda s, r: (s, _swap(r, "1 回目の判定で全部挙げる", "見つけたら挙げる"))),
    ("点 12 が形を写す", lambda s, r: (s, _swap(r, "の 4 つの形を全部照らし", "の 4 つの形（値が有る・null・欄が無い・空）を全部照らし"))),
]


@pytest.mark.parametrize("name, make", INJECT, ids=[n for n, _ in INJECT])
def test_注入_指しが切れると赤(name, make):
    assert problems(*make(S, R)), name
