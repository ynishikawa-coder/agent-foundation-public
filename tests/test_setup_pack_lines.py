"""土台の入口が、使う側の名簿の plugin_sources にある別の repo の目録の行も入れる試験。

意図: 使う側が自分の入れる口を写して持たず、名簿を入口へ渡すだけで、別の repo の目録の plugin も名簿の版で入って立つ。
課題: 別の repo の目録の行は使う側ごとの写しが入れており、手順の直しが片方にしか入らず入れ方・照らし方がずれた。
原因: 名簿（plugin_sources）を読む口が土台の入口に無かった。

claude は作り物（目録の並び・入った台帳を HOME の下の file に持つ）。別の repo は手元の git の repo で、
AF_SETUP_GIT_BASE で ls-remote の読み先をそこへ向ける（本物の網へ出ない）。
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_setup_plugins as base  # noqa: E402  土台の入口の作り物の目録を同じ物で立てる

FAKE = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
from pathlib import Path
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\n")
home = Path(os.environ["HOME"]) / ".claude" / "plugins"
home.mkdir(parents=True, exist_ok=True)
tp, mp = home / "installed_plugins.json", home / "fake_markets.json"
table = json.loads(tp.read_text()) if tp.exists() else {"version": 2, "plugins": {}}
markets = json.loads(mp.read_text()) if mp.exists() else {}
root, packs = os.environ["FAKE_ROOT"], os.environ["AF_SETUP_GIT_BASE"]
rev = lambda d, r: subprocess.run(["git", "-C", d, "rev-parse", r + "^{commit}"], capture_output=True, text=True).stdout.strip()
a = sys.argv[1:]
def save():
    tp.write_text(json.dumps(table)); mp.write_text(json.dumps(markets))
if a[:3] == ["plugin", "marketplace", "list"] and os.environ.get("FAKE_MARKET_LIST_FAIL"):
    sys.exit(1)
elif a[:3] == ["plugin", "marketplace", "list"]:
    print(json.dumps([{"name": "agent-foundation", "source": "github", "repo": "o/r"}]
                     + [dict(m, name=n) for n, m in markets.items()]))
elif a[:3] == ["plugin", "marketplace", "add"]:
    repo, ref = a[3].split("#")
    stale = bool(os.environ.get("FAKE_PACK_STALE")) and not any(m.get("was") for m in markets.values())
    markets[repo.split("/")[1]] = {"source": "github", "repo": repo, "ref": ref, "stale": stale, "was": True}
    save()
elif a[:3] == ["plugin", "marketplace", "remove"]:
    markets.pop(a[3], None)
    markets.setdefault("_gone", {"source": "x", "was": True})
    for k in [k for k in table["plugins"] if k.endswith("@" + a[3])]:  # 本物も目録を外すとその plugin が抜ける
        table["plugins"].pop(k)
    save()
elif a[:3] == ["plugin", "marketplace", "update"]:
    if a[3] == "agent-foundation":
        subprocess.run(["git", "-C", root, "pull", "-q", "--ff-only"], check=True, capture_output=True)
elif a[:2] in (["plugin", "install"], ["plugin", "update"]):
    name, m = a[2].split("@")
    if a[1] == "install" and a[2] in table["plugins"]:
        sys.exit(0)
    if m == "agent-foundation":
        sha = rev(root, "HEAD")
    else:
        mk = markets[m]
        sha = "0" * 40 if mk["stale"] else rev(str(Path(packs) / mk["repo"]), mk["ref"])
    table["plugins"][a[2]] = [{"scope": "user", "installPath": str(home / "cache" / m / name / sha[:12]), "gitCommitSha": sha}]
    save()
elif a[:2] == ["plugin", "uninstall"]:
    table["plugins"].pop(a[2], None)
    save()
elif a[:2] == ["plugin", "list"]:
    print(json.dumps([{"id": k, "scope": "user", "enabled": True, "installPath": v[0]["installPath"]}
                      for k, v in table["plugins"].items()]))
'''


def pack(tmp_path, repo="owner/some-pack", tags=("v1.0.0",)):
    """別の repo（手元の git）を立て、印を打つ。読み先の頭（AF_SETUP_GIT_BASE）を返す。"""
    packs = tmp_path / "packs"
    d = packs / repo
    d.mkdir(parents=True)
    base.git(tmp_path, "init", "-q", "-b", "main", str(d))
    for t in tags:
        (d / "v.txt").write_text(t, encoding="utf-8")
        base.git(d, "add", "-A")
        base.git(d, "commit", "-qm", t)
        base.git(d, "tag", t)
    return packs


def head_of(packs, repo, ref):
    return subprocess.run(["git", "-C", str(packs / repo), "rev-parse", ref + "^{commit}"],
                          capture_output=True, text=True, check=True).stdout.strip()


def go(tmp_path, roster, packs, args=(), **env):
    """入口を作り物の claude で回す。(結果, 打たれた命令, 知らせ, 印) を返す。"""
    root = base.foundation(tmp_path, ["core"])
    fake = tmp_path / "claude"
    fake.write_text(FAKE, encoding="utf-8")
    fake.chmod(0o755)
    home = tmp_path / "home"
    known = home / ".claude" / "plugins" / "known_marketplaces.json"
    known.parent.mkdir(parents=True, exist_ok=True)
    known.write_text(json.dumps({"agent-foundation": {"source": {"source": "github", "repo": "o/r"},
                                                      "installLocation": str(root)}}), encoding="utf-8")
    if roster is not None:
        f = tmp_path / "use" / "plugins.json"
        f.parent.mkdir(exist_ok=True)
        f.write_text(roster if isinstance(roster, str) else json.dumps(roster), encoding="utf-8")
        args = [a.replace("{roster}", str(f)) for a in args]
        env = {k: v.replace("{roster}", str(f)) for k, v in env.items()}
    e = dict(os.environ, HOME=str(home), CLAUDE_BIN=str(fake), FAKE_LOG=str(tmp_path / "log"), FAKE_ROOT=str(root),
             AF_SETUP_GIT_BASE=str(packs), **env)
    if "AF_SETUP_ROSTER" not in env:
        e.pop("AF_SETUP_ROSTER", None)
    r = subprocess.run([sys.executable, str(root / "scripts" / "setup_plugins.py"), *args], capture_output=True,
                       text=True, env=e, timeout=120)
    log = (tmp_path / "log").read_text(encoding="utf-8") if (tmp_path / "log").exists() else ""
    note = home / ".claude" / "CLAUDE.md"
    sf = home / ".claude" / "af-foundation" / "setup.json"
    state = json.loads(sf.read_text(encoding="utf-8")) if sf.exists() else None
    return r, log, (note.read_text(encoding="utf-8") if note.exists() else ""), state


ROSTER = {
    "windows": {"役A": "claude/yaku-a", "役B": "claude/yaku-b"},
    "plugin_sources": [
        {"repo": "ynishikawa-coder/agent-foundation-public", "entry": "scripts/setup_plugins.py"},
        {"repo": "owner/some-pack", "ref": "v1.0.0", "plugins": ["some-agent"]},
        {"repo": "owner/a-pack", "ref": "main", "plugins": ["a-agent"], "window": "役A"},
        {"repo": "owner/b-pack", "ref": "main", "plugins": ["b-agent"], "window": "役B"},
        {"repo": "owner/n-pack", "ref": "main", "plugins": ["n-agent"], "needs": "/no/such/file"},
    ],
}


def packs_all(tmp_path):
    packs = pack(tmp_path)
    for r in ("owner/a-pack", "owner/b-pack", "owner/n-pack"):
        d = packs / r
        d.mkdir(parents=True)
        base.git(tmp_path, "init", "-q", "-b", "main", str(d))
        (d / "x").write_text("x", encoding="utf-8")
        base.git(d, "add", "-A")
        base.git(d, "commit", "-qm", "x")
    return packs


def test_名簿の別の_repo_の行を_ref_固定で入れ_条件に合わない行は入れない(tmp_path):
    packs = packs_all(tmp_path)
    r, log, note, state = go(tmp_path, ROSTER, packs, ["--roster", "{roster}"], AF_WINDOW_BRANCH="claude/yaku-a-20261203")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "plugin marketplace add owner/some-pack#v1.0.0 --scope user" in log
    assert "plugin install some-agent@some-pack --scope user" in log
    assert "plugin install a-agent@a-pack --scope user" in log
    assert "b-agent" not in log and "n-agent" not in log  # 役の違う窓・needs の無い窓には入れない
    assert "plugin install core@agent-foundation --scope user" in log  # 土台の行は今まで通り
    assert "af-plugin-missing" not in note
    assert state["lines"]["plugins"] == ["some-agent@some-pack", "a-agent@a-pack"]
    assert sorted(state["lines"]["skipped"]) == ["owner/b-pack", "owner/n-pack"]
    assert "名簿の別の repo の plugin 2 本も入った" in r.stdout


def test_名簿を渡さなければ今までと同じ(tmp_path):
    """注入: 名簿の口が名簿無しでも目録の並びを触れば赤。"""
    r, log, _, state = go(tmp_path, None, pack(tmp_path))
    assert r.returncode == 0 and "marketplace list" not in log and "marketplace add" not in log
    assert "lines" not in state and r.stdout.strip().startswith("✅ 土台の plugin 1 本")


def test_env_の名簿でも入る_setup_script_の塊を変えずに使える(tmp_path):
    roster = {"plugin_sources": [{"repo": "owner/some-pack", "ref": "v1.0.0", "plugins": ["some-agent"]}]}
    r, log, _, state = go(tmp_path, roster, pack(tmp_path), AF_SETUP_ROSTER="{roster}")
    assert r.returncode == 0 and "plugin install some-agent@some-pack --scope user" in log
    assert state["lines"]["plugins"] == ["some-agent@some-pack"]


def test_古い目録の写しから入れば足し直して名簿の版へ揃える(tmp_path):
    """注入: 作り置きの箱で、目録の写しが古く台帳の commit が名簿の版と違う → 外して足し直し、入れ直す。"""
    packs = pack(tmp_path)
    roster = {"plugin_sources": [{"repo": "owner/some-pack", "ref": "v1.0.0", "plugins": ["some-agent"]}]}
    r, log, note, _ = go(tmp_path, roster, packs, ["--roster", "{roster}"], FAKE_PACK_STALE="1")
    assert r.returncode == 0, r.stdout
    assert "plugin marketplace remove some-pack" in log and "plugin uninstall some-agent@some-pack --scope user" in log
    table = json.loads((tmp_path / "home" / ".claude" / "plugins" / "installed_plugins.json").read_text())
    assert table["plugins"]["some-agent@some-pack"][0]["gitCommitSha"] == head_of(packs, "owner/some-pack", "v1.0.0")


def test_latest_は一番新しい版の印で入れる(tmp_path):
    packs = pack(tmp_path, tags=("v1.2.0", "v1.10.0", "v1.9.9"))
    roster = {"plugin_sources": [{"repo": "owner/some-pack", "ref": "latest", "plugins": ["some-agent"]}]}
    r, log, _, _ = go(tmp_path, roster, packs, ["--roster", "{roster}"])
    assert r.returncode == 0 and "plugin marketplace add owner/some-pack#v1.10.0 --scope user" in log


def test_名簿の形が違えば何も入れず名指す(tmp_path):
    """注入: 知らない欄・window と needs の両書き・windows に無い役 → 半端に入れず、知らせに名指す。"""
    for row in ({"repo": "owner/some-pack", "ref": "v1.0.0", "plugins": ["some-agent"], "branch": "x"},
                {"repo": "owner/some-pack", "ref": "v1.0.0", "plugins": ["some-agent"], "window": "役A", "needs": "/x"},
                {"repo": "owner/some-pack", "ref": "v1.0.0", "plugins": ["some-agent"], "window": "役C"},
                {"repo": "owner/some-pack", "ref": "a;b", "plugins": ["some-agent"]}):
        t = tmp_path / str(abs(hash(json.dumps(row))))
        t.mkdir()
        r, log, note, _ = go(t, {"windows": {"役A": "claude/yaku-a"}, "plugin_sources": [row]}, pack(t), ["--roster", "{roster}"])
        assert r.returncode == 1 and "marketplace add" not in log, row
        assert "名簿の plugin_sources を読めず" in note, row


def test_名簿の_file_が無ければ名指す(tmp_path):
    r, _, note, _ = go(tmp_path, None, pack(tmp_path), ["--roster", str(tmp_path / "無い.json")])
    assert r.returncode == 1 and "名簿の plugin_sources を読めず" in note


@pytest.mark.parametrize("args", [["--roster"], ["--roster="], ["--rooster", "x"], ["--ros", "x"], ["x.json"]])
def test_入口の引数が読めなければ何も入れず名指す(tmp_path, args):
    """注入: `--roster` の値を落とす・綴りを違える・略す・path だけ渡す → 名簿無しと同じ ✅ にせず、何も入れずに知らせる。"""
    r, log, note, _ = go(tmp_path, None, pack(tmp_path), args)
    assert r.returncode == 2 and "土台の入口の引数が読めない" in note and "plugin install" not in log, (args, r.stdout)


def test_roster_は等号の形でも読む(tmp_path):
    """注入: `--roster=<file>` の形を黙って捨てれば名簿の行が入らず赤。"""
    roster = {"plugin_sources": [{"repo": "owner/some-pack", "ref": "v1.0.0", "plugins": ["some-agent"]}]}
    r, log, _, state = go(tmp_path, roster, pack(tmp_path), ["--roster={roster}"])
    assert r.returncode == 0 and "plugin install some-agent@some-pack --scope user" in log, r.stdout
    assert state["lines"]["plugins"] == ["some-agent@some-pack"]


def test_窓の枝が読めなければ役の行を入れも外しもせず名指す(tmp_path):
    """注入: 名簿が git でない dir に在り AF_WINDOW_BRANCH も無い → 「入れない窓」と同じに扱って外し ✅ にせず、名指す。"""
    packs = packs_all(tmp_path)
    r, log, note, state = go(tmp_path, ROSTER, packs, ["--roster", "{roster}"], AF_WINDOW_BRANCH="")
    assert r.returncode == 1, r.stdout
    assert "窓の枝が読めず" in note and "owner/a-pack の行をこの窓に入れるか決められない" in note
    assert "a-agent" not in log and "b-agent" not in log and "uninstall" not in log
    assert "plugin install some-agent@some-pack --scope user" in log  # 役の無い行は今まで通り入る
    assert "owner/a-pack" not in state["lines"]["skipped"]


def test_needs_の在り処が確かめられなければ入れも外しもせず名指す(tmp_path):
    """注入: needs の path が問い合わせで失敗する（名が長すぎる）→ 「無い」と同じに扱わず名指す。"""
    roster = {"plugin_sources": [{"repo": "owner/some-pack", "ref": "v1.0.0", "plugins": ["some-agent"],
                                  "needs": str(tmp_path / ("x" * 300))}]}
    r, log, note, _ = go(tmp_path, roster, pack(tmp_path), ["--roster", "{roster}"])
    assert r.returncode == 1 and "が在るか確かめられず" in note and "some-agent" not in log


def test_入れない行が残っているか読めなければ黙って進まず名指す(tmp_path):
    """注入: 目録の並びが読めない窓で、入れる行が 1 つも無い（全部の行が条件外） → ✅ にせず照らせないと知らせる。"""
    roster = {"windows": {"役B": "claude/yaku-b"},
              "plugin_sources": [{"repo": "owner/some-pack", "ref": "v1.0.0", "plugins": ["some-agent"], "window": "役B"}]}
    r, _, note, state = go(tmp_path, roster, pack(tmp_path), ["--roster", "{roster}"], AF_WINDOW_BRANCH="claude/yaku-a-1",
                           FAKE_MARKET_LIST_FAIL="1")
    assert r.returncode == 1 and "plugin が残っていないかを照らせない" in note
    assert state["lines"]["skipped"] == ["owner/some-pack"]


def seed(tmp_path, markets: dict, plugins: dict):
    """入口を回す前の箱に、目録の並びと入った台帳を置く（作り置きの箱に古い出所が残っている形）。"""
    home = tmp_path / "home" / ".claude" / "plugins"
    home.mkdir(parents=True, exist_ok=True)
    (home / "fake_markets.json").write_text(json.dumps(markets), encoding="utf-8")
    (home / "installed_plugins.json").write_text(json.dumps({"version": 2, "plugins": {
        k: [{"scope": "user", "installPath": str(home / "cache" / k), "gitCommitSha": "1" * 40}] for k in plugins}}),
        encoding="utf-8")


def catalog(tmp_path, name, offers):
    """目録の写し（.claude-plugin/marketplace.json に配る plugin の名）を置き、その dir を返す。"""
    d = tmp_path / "copies" / name
    (d / ".claude-plugin").mkdir(parents=True)
    (d / ".claude-plugin" / "marketplace.json").write_text(
        json.dumps({"name": name, "plugins": [{"name": n, "source": "./" + n} for n in offers]}), encoding="utf-8")
    return str(d)


ONE = {"plugin_sources": [{"repo": "ynishikawa-coder/agent-foundation-public", "entry": "scripts/setup_plugins.py"},
                          {"repo": "owner/some-pack", "ref": "v1.0.0", "plugins": ["some-agent"]}]}


def test_出所が移った古い目録を外し_同じ名の_plugin_が二重に入らない(tmp_path):
    """注入: 名簿に無い GitHub の repo の目録が名簿の plugin と同じ名を配り、そこから入っている → 外して名簿の目録からだけ入る。"""
    seed(tmp_path, {"old-pack": {"source": "github", "repo": "owner/old-pack",
                                 "installLocation": catalog(tmp_path, "old-pack", ["some-agent", "other"])}},
         ["some-agent@old-pack"])
    r, log, note, _ = go(tmp_path, ONE, pack(tmp_path), ["--roster", "{roster}"])
    assert r.returncode == 0, r.stdout + note
    assert "plugin marketplace remove old-pack" in log
    table = json.loads((tmp_path / "home" / ".claude" / "plugins" / "installed_plugins.json").read_text())
    assert [k for k in table["plugins"] if k.startswith("some-agent@")] == ["some-agent@some-pack"]
    assert "ほかの目録からも入っている" not in note


def test_手元の_dir_の目録は外さず_二重に入っていれば名指す(tmp_path):
    """注入: 作り手が手で足した手元の dir の目録から同じ名が入っている → 外さず、二重を ✅ にせず名指す。"""
    seed(tmp_path, {"local": {"source": "directory", "path": catalog(tmp_path, "local", ["some-agent"])}},
         ["some-agent@local"])
    r, log, note, _ = go(tmp_path, ONE, pack(tmp_path), ["--roster", "{roster}"])
    assert r.returncode == 1, r.stdout
    assert "marketplace remove local" not in log
    assert "ほかの目録からも入っている" in note and "some-agent@local" in note


def test_名簿の_plugin_を配らない名簿外の目録は触らない(tmp_path):
    seed(tmp_path, {"else-pack": {"source": "github", "repo": "owner/else-pack",
                                  "installLocation": catalog(tmp_path, "else-pack", ["else-agent"])}},
         ["else-agent@else-pack"])
    r, log, note, _ = go(tmp_path, ONE, pack(tmp_path), ["--roster", "{roster}"])
    assert r.returncode == 0, r.stdout + note
    assert "marketplace remove else-pack" not in log and "else-agent@else-pack" not in log


def test_名簿外の目録の配る物が読めなければ黙って残さず名指す(tmp_path):
    seed(tmp_path, {"lost-pack": {"source": "github", "repo": "owner/lost-pack",
                                  "installLocation": str(tmp_path / "no-such")}}, [])
    r, log, note, _ = go(tmp_path, ONE, pack(tmp_path), ["--roster", "{roster}"])
    assert r.returncode == 1 and "目録 lost-pack（owner/lost-pack）の配る plugin が読めず" in note
    assert "marketplace remove lost-pack" not in log
