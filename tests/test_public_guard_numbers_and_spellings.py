"""公開の検査（public-guard/guard.py）1 つで、番号の形・名前の書き方のゆれ・命令から受け取る顧客の語を照らす。

意図: 個人の情報と会社の名の検査を guard.py 1 つに寄せ、どの repo・どの窓も同じ条件で照らす。
課題: マイナンバー・口座番号・基礎年金番号と、ローマ字・CamelCase・&#…;・%XX で書いた名前は、guard.py では
      すり抜け、別の窓の別の検査（同じ事を別々に書いた写し）だけが拾っていた。顧客の語を file に書かずに渡す口も無かった。
原因: 検査の本体が 3 つに分かれ、足した照合が 1 つにしか入らない形だった。
ここでは、足した照合が当たる事・前の照合より狭めない事・長い英語や ID の中に当てない事を見る。値は皆作り物
（番号は組み立てる。字のまま書くとこの file が公開の検査に当たる）。
"""
import sys

import pytest

from public_guard_box import cli, guard, make_repo

MYNUM = "1234" + "5678" + "9018"          # 検査の数字が合う作り物
MYNUM_BAD = "1234" + "5678" + "9017"      # 検査の数字が合わない
SAME = "1" * 12                           # 全部同じ数字（検査の数字は合うが番号ではない）
ACCOUNT = "123" + "4567"
PENSION = "1234" + "-" + "567890"
KANA = "ホシゾラドウ"                     # 顧客の語（作り物のカナの名）
ASCII_NAME = "zzq" + "Fake Corp"          # 顧客の語（作り物の英字の名・空白入り）


def _personal(text):
    return guard.personal_labels(text)


# ---- 番号の形 ----------------------------------------------------------------

@pytest.mark.parametrize("text", ["番号 " + MYNUM, "番号 " + "-".join([MYNUM[:4], MYNUM[4:8], MYNUM[8:]]),
                                  "番号 " + " ".join([MYNUM[:4], MYNUM[4:8], MYNUM[8:]])])
def test_マイナンバーは検査の数字が合えば当たる(text):
    assert "マイナンバー" in _personal(text)


@pytest.mark.parametrize("text", ["番号 " + MYNUM_BAD, "番号 " + SAME,
                                  "id abcdefghij" + MYNUM + "klmnop",      # 英字と数字の長い ID の中
                                  "番号 9" + MYNUM])                       # 13 桁の一部
def test_マイナンバーに似た数は当てない(text):
    assert "マイナンバー" not in _personal(text)


def test_口座番号と基礎年金番号は語の近くの数だけ当たる():
    assert "口座番号" in _personal("普通 " + ACCOUNT)
    assert "基礎年金番号" in _personal("基礎年金番号: " + PENSION)
    assert "口座番号" not in _personal("件数 " + ACCOUNT)
    assert "基礎年金番号" not in _personal("番号 " + PENSION)


def test_番号はHTMLの文字参照で書いても当たる():
    enc = "".join("&#%d;" % ord(c) for c in MYNUM)
    assert "マイナンバー" in _personal("番号 " + enc)


def test_pattern_skipは番号の形も外し秘密は外さない(tmp_path):
    repo = make_repo(tmp_path / "r")
    (repo / "tool.py").write_text("番号 " + MYNUM + "\n", encoding="utf-8")
    hit = cli(repo, "--files-only")
    assert hit.returncode == 1 and "マイナンバー" in hit.stdout
    assert MYNUM not in hit.stdout                                      # 値は出さない
    skipped = cli(repo, "--files-only", "--pattern-skip", "tool.py")
    assert "マイナンバー" not in skipped.stdout


# ---- 名前の書き方のゆれ ----------------------------------------------------------

def _cust(text, words):
    return bool(guard.customer_hits("x", text, words, None))


@pytest.mark.parametrize("text", ["file hoshizoradou_memo.md", "file hosizoradou.md", "Hoshizorado 様",
                                  "HOSHIZORADO-report"])
def test_カナの顧客の語はローマ字で書いても当たる(text):
    assert _cust(text, [KANA])


@pytest.mark.parametrize("text", ["本文 zzqFakeCorp", "本文 zzq-fake-corp", "本文 zzqfake corp",
                                  "本文 " + "".join("&#x%x;" % ord(c) for c in ASCII_NAME),
                                  "url /p?q=" + "".join("%%%02X" % ord(c) for c in ASCII_NAME),
                                  "本文 " + "".join("\\u%04x" % ord(c) for c in ASCII_NAME)])
def test_英字の顧客の語はCamelCase_ハイフン_文字参照_URLの形でも当たる(text):
    assert _cust(text, [ASCII_NAME])


def test_そのままの字の照合は前と同じに残る():
    assert _cust("本文 " + KANA + " 様", [KANA])
    assert guard.word_hits("x", "本文 xxzzqfake corpyy", [ASCII_NAME])        # 部分の字は前から当たる


@pytest.mark.parametrize("text", ["the hoshizoradouble word", "prehoshizoradou", "zzqfakecorporation"])
def test_詰めた形とローマ字は長い英語の中に当てない(text):
    assert not _cust(text, [KANA, ASCII_NAME])


def test_ローマ字は顧客の語だけ_置かない語には当てない():
    assert not guard.word_hits("x", "file hoshizoradou.md", [KANA])


# ---- --words-from-cmd ---------------------------------------------------------

def _cmd(*lines, code=0):
    body = "; ".join("print(%r)" % s for s in lines) or "pass"
    return "%s -c \"%s; raise SystemExit(%d)\"" % (sys.executable, body.replace('"', '\\"'), code)


def test_命令の語で照らし語は出力に出さない(tmp_path):
    repo = make_repo(tmp_path / "r")
    (repo / "note.md").write_text("Hoshizorado 様の件\n", encoding="utf-8")
    got = cli(repo, "--files-only", "--words-from-cmd", _cmd("# 見出し", KANA))
    assert got.returncode == 1 and "顧客の語" in got.stdout
    assert KANA not in got.stdout + got.stderr and "hoshizorado" not in got.stdout.lower()


def test_命令の語だけで顧客の語の照合が回る(tmp_path):
    repo = make_repo(tmp_path / "r")
    ci = {"GITHUB_ACTIONS": "true"}
    assert cli(repo, "--files-only", env_extra=ci).returncode == 1           # CI で顧客の語がどこにも無いと止まる
    got = cli(repo, "--files-only", "--words-from-cmd", _cmd(KANA), env_extra=ci)
    assert got.returncode == 0 and "置かない物 0" in got.stdout


@pytest.mark.parametrize("lines,code", [((KANA,), 3), (("# 見出しだけ",), 0), ((), 0)])
def test_命令が失敗か語が0なら照らさず止める(tmp_path, lines, code):
    repo = make_repo(tmp_path / "r")
    got = cli(repo, "--files-only", "--words-from-cmd", _cmd(*lines, code=code))
    assert got.returncode == 2 and "顧客の語を受け取れない" in got.stdout
    assert KANA not in got.stdout + got.stderr


def test_出す前の文の口でも命令の語で照らす(tmp_path):
    f = tmp_path / "body.md"
    f.write_text("hoshizorado さんへ\n", encoding="utf-8")
    got = cli(None, "--text", "PR の本文=%s" % f, "--words-from-cmd", _cmd(KANA), cwd=tmp_path)
    assert got.returncode == 1 and "顧客の語" in got.stdout
