#!/usr/bin/env python3
"""土台の入口（scripts/setup_plugins.py）が、使う側の名簿の plugin_sources にある別の repo の目録の行も入れる口。

意図: 使う側の窓が、土台の plugin と一緒に、使う側が名簿に書いた別の repo の目録（版を決めた行）の plugin も 1 本の入口で
  入れて立つ。名簿は使う側の repo に置き、土台はどの使う側の値（repo の名・役の名・枝の頭）も持たない。
課題: 土台の入口は土台の目録しか入れず、別の repo の目録の行は使う側ごとに自分の入れる口（同じ手順の写し）を持っていた。
  写しは手順の直しが片方にしか入らず、入れ方・照らし方・知らせ方がずれていた。
原因: 名簿の形（plugin_sources）を読む口が土台に無く、別の repo の行を入れる手順の正本が土台の外にしか無かった。

名簿（JSON か YAML・使う側の repo の file）:
  plugin_sources: 行の並び。1 行 = {repo: <owner>/<repo>, ref: 枝の名・版の印 vX.Y.Z・版の列 vX.Y（その列の最新の印 vX.Y.Z）・latest, plugins: [名, …],
    needs: 絶対 path（その file が在る窓だけ入れる）, window: 役の名（その役の窓だけ入れる）}。needs と window は一緒に書かない。
    {repo, entry} だけの行は土台そのもの（入口が入れる）＝ここでは飛ばす。知らない欄は止める（黙って無視しない）。
  windows: {役の名: その役の窓の枝の名の頭}（window を書く行が在る時だけ要る）。窓の役は名簿の file の在る repo の今の枝
    （git branch --show-current）の頭で見分ける。AF_WINDOW_BRANCH で枝の名を差し替えられる。
やる事（行ごと・1 行が入らなくても残りの行は入れ、最後に名指す）:
  1. この窓に入れる行: その repo の目録を `marketplace add <repo>#<ref> --scope user` で在らせ（在る目録の ref が違えば外して
     足し直す）、`marketplace update` で追いつかせ、plugin を `plugin install <名>@<目録> --scope user`・`plugin update` する。
     目録の名は名簿に写さず、足した後の `marketplace list --json` から引く。
  2. 入った台帳（installed_plugins.json の gitCommitSha）が名簿の版の commit（git ls-remote）と違えば、目録を足し直して入れ直す。
  0. 名簿に無い GitHub の repo の目録のうち、名簿の行の plugin と同じ名の plugin を配る物（出所が移った古い目録）を外す。
     同じ名の plugin が 2 つの目録から入ると hook が二重に動く。手元の dir の目録（作り手が手で足した試し）は外さない。
  3. 条件（needs・window）に合わない行の plugin が入っていれば外す。
  4. `plugin list --json` で、入れた物が user scope で enabled か、同じ名の plugin がほかの目録からも入っていないかを照らす。
AF_SETUP_GIT_BASE で git ls-remote の読み先の頭を差し替えられる（既定 https://github.com）。
読めない材料は既定で止まる: 枝・needs の file・目録の並び・入った台帳・版の印が読めない時は「無い／条件外」と別の値（None）で
  返し、その行は入れも外しもせず名指す（読めないのを「入れない窓」「無い」と同じに扱って ✅ で終わらない）。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Callable

ROW_KEYS = {"repo", "ref", "plugins", "needs", "window", "entry"}
REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")   # シェルの文・add の出所へそのまま入れて意味が変わらない形
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
LINE_RE = re.compile(r"^v(\d+)\.(\d+)$")   # 版の列: その列の最新の印 vX.Y.Z と読む
LATEST = "latest"
Claude = Callable[..., "subprocess.CompletedProcess | None"]


def load(path: str) -> dict:
    """名簿の file を dict で読む（JSON を先に・読めなければ YAML）。読めなければ ValueError。"""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise ValueError(f"名簿 {path} が読めない（{e}）") from e
    try:
        got = json.loads(text)
    except ValueError:
        try:
            import yaml  # noqa: PLC0415  YAML の名簿の時だけ要る
            got = yaml.safe_load(text)
        except Exception as e:  # noqa: BLE001  PyYAML が無い・形が壊れている
            raise ValueError(f"名簿 {path} が JSON でも YAML でも読めない（{e}）") from e
    if not isinstance(got, dict):
        raise ValueError(f"名簿 {path} の中身が {{…}} でない")
    return got


def needs_ok(v) -> bool:
    """needs が読めるか: 空白・引用符・$・`・\\ を含まない絶対 path。"""
    return isinstance(v, str) and v.startswith("/") and len(v) > 1 and not any(c.isspace() or c in "'\"$`\\" for c in v)


def rows(roster: dict) -> list[dict]:
    """名簿の plugin_sources を、入口が入れる行 [{repo, ref, plugins, needs, window}] にする（entry の行は除く）。
    形が違う行が 1 つでも在れば ValueError（どの行も入れない＝半端に入れて黙らない）。"""
    windows = roster.get("windows") or {}
    if not (isinstance(windows, dict) and all(isinstance(k, str) and isinstance(v, str) and v for k, v in windows.items())):
        raise ValueError("名簿の windows は {役の名: 枝の名の頭} の形で書く")
    src = roster.get("plugin_sources")
    if not isinstance(src, list):
        raise ValueError("名簿に plugin_sources の並びが無い")
    out = []
    for i, s in enumerate(src):
        if not isinstance(s, dict):
            raise ValueError(f"plugin_sources[{i}] が {{…}} でない")
        extra = sorted(set(s) - ROW_KEYS)
        if extra:
            raise ValueError(f"plugin_sources[{i}] に知らない欄 {extra} が在る（使える欄 {sorted(ROW_KEYS)}）")
        repo = s.get("repo")
        if not (isinstance(repo, str) and REPO_RE.match(repo)):
            raise ValueError(f"plugin_sources[{i}] の repo {repo!r} が <owner>/<repo> の形でない")
        if "entry" in s:
            if set(s) != {"repo", "entry"}:
                raise ValueError(f"plugin_sources[{i}]（{repo}）は entry の行＝repo と entry だけを書く（名・版は入口が決める）")
            continue
        ref, names, needs, window = s.get("ref"), s.get("plugins"), s.get("needs"), s.get("window")
        if not (isinstance(ref, str) and REF_RE.match(ref)):
            raise ValueError(f"plugin_sources[{i}]（{repo}）の ref {ref!r} が読めない（枝の名・vX.Y.Z・vX.Y・latest）")
        if not (isinstance(names, list) and names and all(isinstance(n, str) and REF_RE.match(n) for n in names)):
            raise ValueError(f"plugin_sources[{i}]（{repo}）の plugins が名の並びでない")
        if needs is not None and (window is not None or not needs_ok(needs)):
            raise ValueError(f"plugin_sources[{i}]（{repo}）の needs {needs!r} が読めない（絶対 path 1 つ・window と一緒に書かない）")
        if window is not None and window not in windows:
            raise ValueError(f"plugin_sources[{i}]（{repo}）の window {window!r} が名簿の windows に無い")
        out.append({"repo": repo, "ref": ref, "plugins": list(names), "needs": needs, "window": window,
                    "head": windows.get(window) if window else None})
    return out


def branch(roster_path: str) -> str | None:
    """窓の枝の名（AF_WINDOW_BRANCH か、名簿の file の在る repo の今の枝）。読めなければ None（git でない dir・
    detached HEAD・git が落ちる）＝「枝が無い」と同じ '' にしない。"""
    if os.environ.get("AF_WINDOW_BRANCH"):
        return os.environ["AF_WINDOW_BRANCH"]
    try:
        r = subprocess.run(["git", "-C", str(Path(roster_path).resolve().parent), "branch", "--show-current"],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() or None if r.returncode == 0 else None


def wanted(row: dict, br: str | None) -> bool | None:
    """その行をこの窓に入れるか（needs の file が在る・window の枝の頭で始まる・どちらも無ければ全部の窓）。
    決める材料が読めなければ None（入れも外しもしない＝呼び手が名指す）。"""
    if row["needs"] is not None:
        try:
            return Path(row["needs"]).is_file()
        except OSError:  # 権限などで在るか確かめられない
            return None
    if row["head"] is not None:
        return None if br is None else br.startswith(row["head"])
    return True


def ls_remote(repo: str, *refs: str) -> dict | None:
    """git ls-remote の {ref の名: commit}。読めなければ None。"""
    url = f"{os.environ.get('AF_SETUP_GIT_BASE') or 'https://github.com'}/{repo}"
    for _ in range(2):
        try:
            r = subprocess.run(["git", "ls-remote", url, *refs], capture_output=True, text=True, timeout=30,
                               env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0:
            got = {}
            for line in r.stdout.splitlines():
                h, _, name = line.partition("\t")
                got[name] = h
            return got
    return None


def resolve(row: dict) -> tuple[str, str | None]:
    """(入れる ref, その commit)。latest は一番新しい vX.Y.Z の印に、版の列 vX.Y はその列で一番新しい vX.Y.Z の印に
    置き換える（引けなければ ValueError）。"""
    ref = row["ref"]
    line = LINE_RE.match(ref)
    if ref == LATEST or line:
        tags = _tags(row["repo"])
        if tags is None:
            raise ValueError(f"{row['repo']} の印の並び（git ls-remote --tags）が読めず {ref} を決められない")
        vers = [(v, n) for n in tags for m in [TAG_RE.match(n)] if m
                for v in [tuple(int(x) for x in m.groups())] if not line or v[:2] == tuple(int(x) for x in line.groups())]
        if not vers:
            want = f"版の列 {ref}（{ref}.Z の印）" if line else "latest（一番新しい vX.Y.Z の印）"
            raise ValueError(f"{row['repo']} の {want}が引けない")
        ref = max(vers)[1]
    got = ls_remote(row["repo"], f"refs/heads/{ref}", f"refs/tags/{ref}", f"refs/tags/{ref}^{{}}") or {}
    for k in (f"refs/tags/{ref}^{{}}", f"refs/tags/{ref}", f"refs/heads/{ref}"):
        if got.get(k):
            return ref, got[k]
    return ref, None


def _tags(repo: str) -> list[str] | None:
    """印の名の並び。読めなければ None（印が 0 の [] と分ける）。"""
    url = f"{os.environ.get('AF_SETUP_GIT_BASE') or 'https://github.com'}/{repo}"
    try:
        r = subprocess.run(["git", "ls-remote", "--tags", url], capture_output=True, text=True, timeout=30,
                           env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return [ln.split("\trefs/tags/", 1)[1].removesuffix("^{}") for ln in r.stdout.splitlines() if "\trefs/tags/" in ln]


def _json(claude: Claude, *args: str):
    r = claude(*args)
    try:
        return json.loads(r.stdout) if r is not None and r.returncode == 0 else None
    except ValueError:
        return None


def _ok(claude: Claude, *args: str) -> bool:
    r = claude(*args)
    return r is not None and r.returncode == 0


def find_market(claude: Claude, repo: str) -> dict | None:
    """その repo を出所に持つ目録の行（marketplace list --json）。無ければ {}・読めなければ None。"""
    got = _json(claude, "plugin", "marketplace", "list", "--json")
    if not isinstance(got, list):
        return None
    for m in got:
        if isinstance(m, dict) and m.get("source") == "github" and str(m.get("repo", "")).lower() == repo.lower():
            return m
    return {}


def ensure_market(claude: Claude, repo: str, ref: str) -> str:
    """repo#ref の目録を在らせて追いつかせ、目録の名を返す。できなければ ValueError（訳つき）。"""
    cur = find_market(claude, repo)
    if cur is None:
        raise ValueError("claude plugin marketplace list --json が読めない")
    if cur and cur.get("ref") != ref:
        _ok(claude, "plugin", "marketplace", "remove", str(cur.get("name")))
        cur = {}
    if not cur:
        if not _ok(claude, "plugin", "marketplace", "add", f"{repo}#{ref}", "--scope", "user"):
            raise ValueError(f"目録 {repo}#{ref} を足せない")
        cur = find_market(claude, repo) or {}
        if not cur.get("name"):
            raise ValueError(f"目録 {repo}#{ref} を足したのに目録の並びに見えない")
    if not _ok(claude, "plugin", "marketplace", "update", cur["name"]):
        raise ValueError(f"目録 {cur['name']} を取り直せない")
    return cur["name"]


def catalog_names(home: Path, market: dict) -> set[str] | None:
    """目録の写し（marketplace list の installLocation・無ければ known_marketplaces.json の同じ名の行）の marketplace.json が
    配る plugin の名。読めなければ None。"""
    loc = market.get("installLocation")
    if not loc:
        try:
            known = json.loads((home / "plugins" / "known_marketplaces.json").read_text(encoding="utf-8"))
            loc = (known.get(market.get("name")) or {}).get("installLocation")
        except (OSError, ValueError, AttributeError):
            return None
    try:
        got = json.loads((Path(str(loc)) / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        return {str(e.get("name")) for e in (got.get("plugins") or []) if isinstance(e, dict)}
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def drop_stale(claude: Claude, home: Path, repos: set[str], names: set[str]) -> list[str]:
    """名簿に無い GitHub の repo の目録のうち、names と同じ名の plugin を配る物を外す。揃わない訳の並びを返す。"""
    got = _json(claude, "plugin", "marketplace", "list", "--json")
    if not isinstance(got, list):
        return ["claude plugin marketplace list --json が読めず、出所が移った古い目録（同じ名の plugin を配る物）を照らせない"]
    bad = []
    for m in got:
        if not (isinstance(m, dict) and m.get("name") and m.get("source") == "github"
                and str(m.get("repo", "")).lower() not in repos):
            continue
        offers = catalog_names(home, m)
        if offers is None:
            bad.append(f"目録 {m['name']}（{m.get('repo')}）の配る plugin が読めず、名簿の plugin と同じ名を配る古い目録かを照らせない")
        elif offers & names and not _ok(claude, "plugin", "marketplace", "remove", str(m["name"])):
            bad.append(f"出所が移った古い目録 {m['name']}（{m.get('repo')}）を外せない（{' '.join(sorted(offers & names))} が二重に入る）")
    return bad


def doubled(listed: list, ids: list[str]) -> list[str]:
    """入れた <名>@<目録> と同じ名の plugin が、ほかの目録から user scope で enabled に入っている物（<名>@<ほかの目録>）。"""
    mine = {i.split("@", 1)[0]: i for i in ids}
    return sorted(x["id"] for x in listed if isinstance(x, dict) and isinstance(x.get("id"), str)
                  and x.get("scope") == "user" and x.get("enabled")
                  and x["id"].split("@", 1)[0] in mine and x["id"] != mine[x["id"].split("@", 1)[0]])


def installed(home: Path) -> dict | None:
    """<名>@<目録> → 入った commit（installed_plugins.json の user scope の行）。file が無ければ {}・読めなければ None。"""
    try:
        raw = json.loads((home / "plugins" / "installed_plugins.json").read_text(encoding="utf-8")).get("plugins") or {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(raw, dict):
        return None
    return {k: str(r.get("gitCommitSha") or "") for k, recs in raw.items() if isinstance(recs, list)
            for r in recs if isinstance(r, dict) and r.get("scope", "user") == "user"}


def install_row(claude: Claude, home: Path, row: dict) -> tuple[list[str], str | None]:
    """1 行を入れて (入れた id, 揃わない訳か None)。"""
    try:
        ref, want = resolve(row)
        market = ensure_market(claude, row["repo"], ref)
    except ValueError as e:
        return [], f"{row['repo']} の行を入れられない（{e}）"
    ids = [f"{p}@{market}" for p in row["plugins"]]
    for pid in ids:
        claude("plugin", "install", pid, "--scope", "user")
        claude("plugin", "update", pid)
    if want is None:
        return ids, f"{row['repo']}#{ref} の commit が引けず、入った版を照らせない"
    unread = f"入った台帳（installed_plugins.json）が読めず、{row['repo']} の plugin が名簿の版 {ref} かを照らせない"
    have = installed(home)
    if have is None:
        return ids, unread
    off = [pid for pid in ids if have.get(pid) != want]
    if off:  # 作り置きの箱の古い目録の写しから入った: 目録を足し直して入れ直す
        claude("plugin", "marketplace", "remove", market)
        claude("plugin", "marketplace", "add", f"{row['repo']}#{ref}", "--scope", "user")
        for pid in off:
            claude("plugin", "uninstall", pid, "--scope", "user")
            claude("plugin", "install", pid, "--scope", "user")
        have = installed(home)
        if have is None:
            return ids, unread
        off = [pid for pid in ids if have.get(pid) != want]
        if off:
            return ids, f"{row['repo']} の plugin が名簿の版 {ref}（{want[:12]}）に揃っていない: {' '.join(off)}"
    return ids, None


def drop_row(claude: Claude, row: dict) -> str | None:
    """条件に合わない窓で、その行の plugin が入っていれば外す。外せない・入っているか読めなければ訳（黙って進まない）。"""
    cur = find_market(claude, row["repo"])
    if cur is None:
        return f"claude plugin marketplace list --json が読めず、この窓に入れない行（{row['repo']}）の plugin が残っていないかを照らせない"
    if not cur:
        return None
    have = _json(claude, "plugin", "list", "--json")
    if not isinstance(have, list):
        return f"claude plugin list --json が読めず、この窓に入れない行（{row['repo']}）の plugin が残っていないかを照らせない"
    ids = {x.get("id") for x in have if isinstance(x, dict)}
    left = [f"{p}@{cur['name']}" for p in row["plugins"] if f"{p}@{cur['name']}" in ids
            and not _ok(claude, "plugin", "uninstall", f"{p}@{cur['name']}", "--scope", "user")]
    return f"この窓に入れない行（{row['repo']}）の plugin を外せない: {' '.join(left)}" if left else None


def run(claude: Claude, home: Path, roster_path: str) -> tuple[list[str], dict]:
    """名簿の別の repo の行を入れる。(揃わない訳の並び, 印に書く物) を返す。"""
    try:
        roster = load(roster_path)
        got = rows(roster)
    except ValueError as e:
        return [f"名簿の plugin_sources を読めず、別の repo の目録の行を入れていない（{e}）"], {"roster": roster_path, "error": str(e)}
    br = branch(roster_path) if any(r["head"] for r in got) else None
    repos = {str(s["repo"]).lower() for s in roster["plugin_sources"]}  # entry の行（土台）も名簿の repo
    bad: list[str] = drop_stale(claude, home, repos, {p for r in got for p in r["plugins"]}) if got else []
    ids: list[str] = []
    skipped: list[str] = []
    for row in got:
        want = wanted(row, br)
        if want is None:  # 決める材料が読めない: 入れも外しもせず名指す（入れない窓と同じに扱って ✅ で終えない）
            what = (f"needs の file {row['needs']} が在るか確かめられず" if row["needs"] is not None else
                    f"窓の枝が読めず（{Path(roster_path).resolve().parent} が git でない・detached HEAD。AF_WINDOW_BRANCH で渡せる）")
            why = f"{what}、{row['repo']} の行をこの窓に入れるか決められない（入れも外しもしていない）"
        elif not want:
            skipped.append(row["repo"])
            why = drop_row(claude, row)
        else:
            mine, why = install_row(claude, home, row)
            ids += mine
        if why:
            bad.append(why)
    have = _json(claude, "plugin", "list", "--json")
    if not isinstance(have, list):
        bad.append("claude plugin list --json が読めず、別の repo の目録の行が入ったかを照らせない")
        lack = list(ids)
    else:
        ok = {x.get("id") for x in have if isinstance(x, dict) and x.get("scope") == "user" and x.get("enabled")}
        lack = [i for i in ids if i not in ok]
        if lack:
            bad.append(f"名簿の別の repo の plugin が入っていない: {' '.join(lack)}")
        two = doubled(have, ids)
        if two:
            bad.append(f"名簿の別の repo の plugin と同じ名の plugin がほかの目録からも入っている（hook が二重に動く）: {' '.join(two)}")
    return bad, {"roster": roster_path, "branch": br, "plugins": ids, "missing": lack, "skipped": skipped}
