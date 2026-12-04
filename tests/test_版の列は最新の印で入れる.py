"""名簿の行の ref に版の列 vX.Y を書くと、その列で一番新しい印 vX.Y.Z で入る約束の試験。

意図: 使う側が名簿に「v0.64」と版の列で書けば、直しの版（v0.64.1・v0.64.2 …）が出るたびに名簿を書き換えずに、
  その列の最新の印で入って立つ。
課題: ref は枝の名・vX.Y.Z・latest しか読めず、版の列を書くと枝の名として引いて commit が引けず、入った版を照らせなかった。
原因: resolve が印の並びから選ぶ道を latest（全部の印の最大）しか持たず、同じ X.Y の中の最大を選ぶ道が無かった。

別の repo は手元の git の repo（test_setup_pack_lines の作り物）で、本物の網へ出ない。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_setup_pack_lines import go, head_of, pack  # noqa: E402  同じ作り物の claude と別の repo を使う

TAGS = ("v0.63.0", "v0.63.10", "v0.63.2", "v0.64.0", "v1.63.9")


def _roster(ref):
    return {"plugin_sources": [{"repo": "owner/some-pack", "ref": ref, "plugins": ["some-agent"]}]}


def test_版の列はその列で一番新しい印で入る(tmp_path):
    packs = pack(tmp_path, tags=TAGS)
    r, log, note, _ = go(tmp_path, _roster("v0.63"), packs, ["--roster", "{roster}"])
    assert r.returncode == 0, r.stdout + note
    assert "plugin marketplace add owner/some-pack#v0.63.10 --scope user" in log
    table = json.loads((tmp_path / "home" / ".claude" / "plugins" / "installed_plugins.json").read_text())
    assert table["plugins"]["some-agent@some-pack"][0]["gitCommitSha"] == head_of(packs, "owner/some-pack", "v0.63.10")


def test_版の列の印が無ければ入れず分かる文で名指す(tmp_path):
    """注入: 名簿が v0.65 を指すが、その列の印がまだ無い → 別の列の印や枝で黙って入れず、列の名で知らせる。"""
    r, log, note, _ = go(tmp_path, _roster("v0.65"), pack(tmp_path, tags=TAGS), ["--roster", "{roster}"])
    assert r.returncode == 1, r.stdout
    assert "marketplace add owner/some-pack" not in log
    assert "owner/some-pack の 版の列 v0.65（v0.65.Z の印）が引けない" in note
