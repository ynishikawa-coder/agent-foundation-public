#!/usr/bin/env python3
"""土台の plugin を全部入れる入口（使う側の環境の setup script が、土台の目録を足した後にこの 1 本を呼ぶ）。

意図: 使う側の窓が、plugin の名を写さず 1 本の入口で、土台の plugin（と使う側の名簿に書いた別の repo の目録の行）を名簿の版で入れて立つ。
課題: 名を写した setup script・使う側ごとの入れる口の写しは、土台や名簿が変わっても古いまま入れ、入れ損ねが黙って残った。
原因: 入れる物の正本（配りの器・名簿）を入口が直に読まず、使う側の写しが正本の代わりをしていた。

使う側は plugin の名を写して持たない。入れる物は、この file と同じ checkout の配りの器
（`.claude-plugin/marketplace.json`）を直に読む。土台が plugin を足せば、次に立つ窓から黙って入る。

やる事:
  0. `claude plugin marketplace update <目録>` で目録の clone を出所の先端へ取り直す（前の setup の clone が残る容器では
     `marketplace add` が「already on disk」で何もせず、`plugin update` も目録を進めないので、打たないと古い名簿のまま入る）。
     取り直して入口そのものが変わっていれば、新しい入口へ 1 度だけ移る（古い入口の手順で新しい名簿を入れない）。
  1. 取り直した配りの器の plugin を全部 `claude plugin install <名>@<目録> --scope user` し、`claude plugin update` で追いつかせる。
     入った台帳に在る同じ目録の plugin のうち、取り直した配りの器に無い物（土台が畳んだ物）は `claude plugin uninstall`
     で外す（目録の外の plugin は触らない・取り直せなかった時は外さない）。
  2. `claude plugin list --json` で全部が user scope で enabled か、入った台帳（installed_plugins.json の gitCommitSha）が
     目録の clone の HEAD（＝名簿の版）と同じかを照らす。台帳は installPath が list の読まれる dir と同じ行だけを読み、
     無ければ「分からない」と名指す（別の dir の行の版で揃ったと見ない）。取り直しに失敗した時も名指す（古い名簿で入れたと分かるように）。
  3. 入っていない・名簿の版に揃っていない物があれば、窓が起動時に必ず読む `~/.claude/CLAUDE.md` に名指しの知らせを 1 行書く（全部入れば消す）。
  4. この入口で入れた印を `~/.claude/af-foundation/setup.json` に書く（plugin core の起動の hook が、印の無い窓＝
     古い形の setup script で立った窓を名指しする）。印には、入れた時の出所の main の先端（main_at_setup）も書く
     （起動の hook が、入った commit をこれと比べて「setup が古い物を入れた」と「setup の後に main が進んだ」を分ける）。
  5. 名簿（`--roster <名簿の file>` か env AF_SETUP_ROSTER）が渡された時だけ、名簿の plugin_sources にある別の repo の目録の行も
     入れる（手順と名簿の形は scripts/setup_lines.py）。揃わなければ 3 の知らせに足し、印に lines を書く。渡さなければ今までと同じ。

使い方（setup script の形は docs/核の届け方.md）: python3 <目録の checkout>/scripts/setup_plugins.py
  CLAUDE_BIN で claude の場所を差し替えられる（既定 claude）。
  別の repo の行も入れる: python3 <目録の checkout>/scripts/setup_plugins.py --roster <名簿の file>
  （setup script の塊を変えずに使うなら、塊の前で export AF_SETUP_ROSTER=<名簿の file の絶対 path>）。
exit: 0=全部が名簿の版で入った / 1=入っていない・版が揃わない・目録を取り直せない（知らせは書いた）/ 2=配りの器・入口の引数が読めない（知らせは書いた）
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / ".claude-plugin" / "marketplace.json"
MARK = "<!-- af-plugin-missing -->"
REEXEC = "AF_SETUP_REEXEC"  # 取り直した新しい入口へ移った印（2 度は移らない）
FROM_CLONE = "AF_SETUP_FROM_CLONE"  # 目録の clone の入口へ移った印（2 度は移らない）
ROSTER = "AF_SETUP_ROSTER"  # 使う側の名簿の file（--roster も env に移す＝入口を移っても引数が消えない）
sys.path.insert(0, str(ROOT / "plugins" / "core" / "scripts"))
import kaku  # noqa: E402  目録の枝・出所の先端の聞き方の正本（起動の hook と同じ物を読む・写さない）
STATE = "setup.json"  # plugin core の kaku.py が読む印の file 名（~/.claude/af-foundation/ の下）
ROOT_CAUSE = "直し: 1 つずつ入れ直すだけで済ませず、意図（窓が土台の plugin を全部入れて立つ）とのずれから入り、入らない形になった原因を細目 §3「まず構造を疑う」で探して直す"
FIX = ("AI が環境の setup script を docs/核の届け方.md の形に照らして直す（道具 get_environment → update_environment）。"
       "直せない時（他のアカウントの環境・道具が無い）だけオーナーへ知らせる。")


def home() -> Path:
    return Path(os.environ.get("HOME") or "~").expanduser() / ".claude"


# 自動の要約を文脈の約 20 万 token で走らせる（窓の上限 100 万のままだと要約が 80 万前後まで走らず、道具を打つたびに
# 大きな文脈を読み直す＝費用の大半。オーナー同意 2026-11-22）。人が自分で置いた値は替えない。
COMPACT_WINDOW = 200_000


def compact_window() -> bool:
    """~/.claude/settings.json に autoCompactWindow が無ければ置く。置いた・既に在る＝True、書けない＝False。"""
    p = home() / "settings.json"
    try:
        cur = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        if not isinstance(cur, dict):
            return False
        if "autoCompactWindow" in cur:
            return True
        cur["autoCompactWindow"] = COMPACT_WINDOW
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, p)
        return True
    except (OSError, ValueError):
        return False


def catalog(manifest: Path = MANIFEST) -> tuple[str, list[str]]:
    """配りの器の (目録の名, plugin の名の並び)。読めない・空なら ValueError（黙って 0 本で進まない）。"""
    try:
        m = json.loads(manifest.read_text(encoding="utf-8"))
        name = m["name"]
        names = [p["name"] for p in m["plugins"]]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ValueError(f"配りの器 {manifest} が読めない（{e}）") from e
    if not (isinstance(name, str) and name and names and all(isinstance(n, str) and n for n in names)):
        raise ValueError(f"配りの器 {manifest} に目録の名か plugin が無い")
    return name, names


def claude(*args: str, cwd: str | None = None) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run([os.environ.get("CLAUDE_BIN") or "claude", *args], capture_output=True, text=True,
                              timeout=300, cwd=cwd)
    except (OSError, subprocess.SubprocessError):
        return None


def listed() -> dict[str, str | None]:
    """{plugin の id: 読まれる dir（installPath）}（`claude plugin list --json` の user scope で enabled の物）。
    claude を呼べない・失敗した・答えが読めない時は ValueError（「1 本も入っていない」と読まない）。"""
    r = claude("plugin", "list", "--json")
    if r is None:
        raise ValueError("claude plugin list を呼べない")
    if r.returncode != 0:
        why = (r.stderr or "").strip().splitlines()
        raise ValueError(f"claude plugin list が {r.returncode} で失敗した" + (f": {why[-1]}" if why else ""))
    try:
        rows = json.loads(r.stdout)
    except ValueError as e:
        raise ValueError(f"claude plugin list の答えが JSON として読めない: {e}") from None
    if not isinstance(rows, list):
        raise ValueError(f"claude plugin list の答えの形が list でない（{type(rows).__name__}）")
    return {x.get("id"): x.get("installPath") for x in rows if isinstance(x, dict) and x.get("scope") == "user" and x.get("enabled")}


def catalog_entry(market: str) -> dict:
    """目録の登録（known_marketplaces.json の行）。file か行が無ければ {}。在るのに読めない・形が違う時は
    ValueError（「登録が無い」と読んで clone の外の入口のまま入れない）。"""
    path = home() / "plugins" / "known_marketplaces.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise ValueError(f"{path} が読めない: {type(e).__name__}: {e}") from None
    if not isinstance(rows, dict):
        raise ValueError(f"{path} の形が dict でない（{type(rows).__name__}）")
    m = rows.get(market)
    if m is not None and not isinstance(m, dict):
        raise ValueError(f"{path} の目録 {market} の行の形が dict でない（{type(m).__name__}）")
    return m or {}


def root_is_clone(market: str) -> bool:
    """この入口の在り処（ROOT）が目録の clone（installLocation）と同じ dir か。違えば名簿の版も出所も ROOT から読まない。"""
    return _same_dir(catalog_entry(market).get("installLocation"), ROOT)


def catalog_head(market: str | None = None) -> str | None:
    """目録の clone の HEAD（名簿の版）。分からなければ None（揃ったと見なさない）。
    入口が目録の clone の外（開発の checkout など）で回った時は None（作業の枝の HEAD を名簿の版と取らない）。"""
    if market is not None and not root_is_clone(market):
        return None
    try:
        r = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def _same_dir(a, b) -> bool:
    try:
        return bool(a) and bool(b) and Path(a).resolve() == Path(b).resolve()
    except (OSError, ValueError):
        return False


def installed_shas(market: str, where: dict[str, str | None]) -> dict[str, str | None]:
    """{plugin の名: 入った commit}（Claude Code が入れた時に書く台帳 ~/.claude/plugins/installed_plugins.json から）。

    読むのは installPath が、その plugin の読まれる dir（where＝`claude plugin list` の installPath）と同じ行だけ。
    合う行が無ければ None（＝分からない）。最初の行・別の dir の行（project scope・前に別の所へ入った）の版で揃いを決めない。
    台帳が無ければ {}。在るのに読めない・形が違う時は ValueError（どの plugin の版も「分からない」と取り違えない）。"""
    path = home() / "plugins" / "installed_plugins.json"
    try:
        table = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise ValueError(f"入った台帳 {path} が読めない: {type(e).__name__}: {e}") from None
    rows = table.get("plugins", {}) if isinstance(table, dict) else None
    if not isinstance(rows, dict):
        raise ValueError(f"入った台帳 {path} の plugins の形が dict でない")
    out = {}
    for key, row in rows.items():
        name, _, m = str(key).partition("@")
        if m != market:
            continue
        hit = [r for r in row if isinstance(r, dict) and _same_dir(r.get("installPath"), where.get(key))] \
            if isinstance(row, list) else []
        out[name] = (hit[0].get("gitCommitSha") or None) if hit else None
    return out


SCOPE_SETTINGS = {"project": "settings.json", "local": "settings.local.json"}  # project・local scope の有効の行の在り処（repo の .claude/ の下）


def _ledger_rows() -> dict:
    """入った台帳の plugins（{id: [行]}）。台帳が無ければ {}。在るのに読めない・形が違う時は ValueError。"""
    path = home() / "plugins" / "installed_plugins.json"
    try:
        table = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise ValueError(f"入った台帳 {path} が読めない: {type(e).__name__}: {e}") from None
    rows = table.get("plugins", {}) if isinstance(table, dict) else None
    if not isinstance(rows, dict):
        raise ValueError(f"入った台帳 {path} の plugins の形が dict でない")
    return rows


def _drop_enabled(settings: Path, key: str) -> bool:
    """repo の設定 file の enabledPlugins から key の行だけを消す（ほかの行・設定の形は替えない）。無ければ何もしない。
    消せた・無かった＝True、在るのに読めない・書けない＝False。"""
    try:
        data = json.loads(settings.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False
    on = data.get("enabledPlugins") if isinstance(data, dict) else None
    if not isinstance(on, dict) or key not in on:
        return True
    del on[key]
    try:
        settings.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        return False
    return True


def _drop_copy(market: str, name: str) -> bool:
    """畳んだ plugin の入った写し（~/.claude/plugins/cache/<目録>/<名>/＝skill・hook の本体）を消す。台帳にその名の行が
    1 つも残っていない時だけ（どこかの scope で入っている間は消さない）。消せた・無かった＝True。"""
    d = home() / "plugins" / "cache" / market / name
    if not d.exists():
        return True
    shutil.rmtree(d, ignore_errors=True)
    return not d.exists()


def drop_gone(market: str, names: list[str]) -> tuple[list[str], list[str]]:
    """入った台帳に在る目録 market の plugin のうち、取り直した名簿 names に無い物（土台が畳んだ plugin）を、入った
    scope ごとに `claude plugin uninstall` で外す。(外した名, 外せなかった名)。目録 market の外の plugin（使う側が自分で
    足した物）は見ない。名簿に在る物を替えるだけでは、畳んだ plugin が古い版のまま入り続け、その hook が次に立つ窓でも動く。
    外した plugin の hook は、もう立っている窓でも hook の入口 hook_run.py が回さない（台帳に行が無く名簿にも無い）。
    project・local scope で入った物は、その repo（行の projectPath）で外し、repo の .claude/ の設定の enabledPlugins の
    その行も消す（CLI が残しても有効の行を残さない）。全部の scope で外れたら、入った写し（cache の dir＝skill の本体）も消す。
    台帳が無ければ外す物は無い。在るのに読めない・形が違う時は ValueError（「外す物が無い」と読まない）。"""
    gone = {}
    for key, row in _ledger_rows().items():
        name, _, m = str(key).partition("@")
        if m == market and name not in names and isinstance(row, list):
            hits = [r for r in row if isinstance(r, dict) and r.get("scope") in ("user", *SCOPE_SETTINGS)]
            if hits:
                gone[name] = hits
    removed, left = [], []
    for name in sorted(gone):
        key, ok = f"{name}@{market}", True
        for r in gone[name]:
            scope, repo = r.get("scope"), r.get("projectPath")
            if scope != "user" and not (isinstance(repo, str) and Path(repo).is_dir()):
                ok = False  # 外す repo が分からない・無い: 有効の行を消せたと読まない
                continue
            got = claude("plugin", "uninstall", key, "--scope", scope, cwd=None if scope == "user" else repo)
            ok = ok and got is not None and got.returncode == 0
            if scope != "user":
                ok = _drop_enabled(Path(repo) / ".claude" / SCOPE_SETTINGS[scope], key) and ok
        try:
            still = bool(_ledger_rows().get(key))
        except ValueError:
            still = True
        ok = ok and not still and _drop_copy(market, name)
        (removed if ok else left).append(name)
    return removed, left


def main_tip(market: str | None = None) -> str | None:
    """目録が追う枝（source の ref＝`marketplace add <repo>#<枝>`。無ければ main）の先端を、目録の clone の出所へ直に聞く
    （取り直した clone の HEAD でなく出所の今の先端）。正本は kaku.source_ref・source_tip（起動の hook と同じ比べ方）。
    入口が目録の clone の外で回った時と、手元の dir・file から入れた目録（kaku.LOCAL_SOURCES＝出所が無く起動の hook も比べない）は None。
    出所に聞けない時は kaku.Incomparable（main が訳を名指す）。"""
    if market is not None and not root_is_clone(market):
        return None
    entry = catalog_entry(market) if market is not None else {}
    src = entry.get("source") if isinstance(entry.get("source"), dict) else {}
    if src.get("source") in kaku.LOCAL_SOURCES:
        return None
    return kaku.source_tip(str(ROOT), kaku.source_ref(entry))


def notice(text: str | None) -> None:
    """~/.claude/CLAUDE.md の知らせの行を替える（text が None なら消すだけ）。直し方 FIX はどの知らせにもここで付ける。"""
    path = home() / "CLAUDE.md"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        old = path.read_text(encoding="utf-8").splitlines(keepends=True) if path.exists() else []
        keep = [line for line in old if not line.startswith(MARK)]
        if text:
            if keep and not keep[-1].endswith("\n"):
                keep[-1] += "\n"
            keep.append(f"{MARK} {text}{FIX}\n")
        path.write_text("".join(keep), encoding="utf-8")
    except OSError as e:
        print(f"✗ {path} に知らせを書けない: {e}", file=sys.stderr)


def save_state(state: dict) -> None:
    try:
        d = home() / "af-foundation"
        d.mkdir(parents=True, exist_ok=True)
        (d / STATE).write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        if state.get("catalog_sha"):
            # 版ごとにも残す: 起動の時に別の口がこの入口を回し直すと setup.json は新しい版の記録に替わる。窓の中で
            # 動いている版の記録を、並んで走る起動の hook（plugin core の kaku.py）が版の名で引けるようにする。
            (d / f"setup-{state['catalog_sha']}.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    except OSError as e:  # 印が無いと起動の hook が「古い形の setup script」と取り違えるので、書けなかった事を残す
        print(f"✗ 入れた印を書けない（起動の時に古い形と取り違えられる）: {e}", file=sys.stderr)
        return
    prune(d, state.get("catalog_sha"), state.get("market"))


KEEP_DAYS = 14  # 窓の記録と取り置きを残す日数（これより長く触られていない物は、もう立っていない窓の物）
FIXED = {STATE, "refresh.json", "refresh.lock"}  # 記録の置き場で版・窓に依らず 1 つの物（消さない）


def prune(d: Path, now_sha: str | None, market: str | None, now: float | None = None) -> list[Path]:
    """版ごと・窓ごとの記録が積もらないよう、古い物を消す。消した物を返す（消せない物は黙って残す＝次の setup がまた見る）。
    - setup-<版>.json: 今入れた版は残す。ほかの版は、その版の plugin core の入った写し（cache/<目録>/core/<版の頭 12 字>）が
      まだ在る間は、触られた日に依らず残す（その版で立った窓が動きうる＝起動の hook が版の名で記録を引く。KEEP_DAYS より
      前に立って今も動く窓の記録を、日付だけで消さない）。写しが無い版の記録は消す。
    - 窓の記録（<session>.json・.context）と照らしの取り置き（kaku の af-kaku-olds）: KEEP_DAYS より長く触られていない物。"""
    now = time.time() if now is None else now
    old = now - KEEP_DAYS * 86400
    cache = home() / "plugins" / "cache" / (market or "") / "core"

    def stale(f: Path) -> bool:
        try:
            return f.stat().st_mtime < old
        except OSError:
            return False

    gone = []
    for f in list(d.iterdir()) if d.is_dir() else []:
        if f.name in FIXED or not f.is_file():
            continue
        if f.name.startswith("setup-") and f.suffix == ".json":
            sha = f.name[len("setup-"):-len(".json")]
            if sha == now_sha or (market and (cache / sha[:12]).is_dir()):
                continue
        elif not (f.suffix in (".json", ".context") and stale(f)):
            continue
        gone.append(f)
    olds = kaku._olds_cache_dir()
    gone += [f for f in (olds.iterdir() if olds.is_dir() else []) if f.is_file() and stale(f)]
    out = []
    for f in gone:
        try:
            f.unlink()
            out.append(f)
        except OSError:
            pass
    return out


def refresh(market: str) -> bool:
    """目録の clone を出所の先端へ取り直す。入口そのものが変わったら新しい入口へ移る（戻らない）。"""
    before = Path(__file__).read_bytes()
    r = claude("plugin", "marketplace", "update", market)
    if not (r and r.returncode == 0):
        return False
    try:
        after = Path(__file__).read_bytes()
    except OSError:  # 取り直した出所で入口が消えた・名が変わった: 移る先が無いので今の入口で入れる（名簿は読み直す・揃いは照らす）
        after = before
    if os.environ.get(REEXEC) != "1" and after != before:
        sys.stdout.flush()
        os.execve(sys.executable, [sys.executable, str(Path(__file__).resolve())], dict(os.environ, **{REEXEC: "1"}))
    return True


class _Args(argparse.ArgumentParser):
    def error(self, message):  # 引数の読み損ねを exit 2 の黙った終わりにせず、呼び手が知らせに書く訳にする
        raise ValueError(message)


def take_roster(argv: list[str]) -> None:
    """入口の引数を 1 か所で読む（argparse・--roster <file> と --roster=<file> の両方）。--roster は絶対 path にして env へ移す
    （execve で入口を移っても残る）。知らない引数・値の無い --roster は ValueError（黙って名簿無しと同じ動きにしない）。"""
    ap = _Args(prog="setup_plugins.py", add_help=False, allow_abbrev=False)
    ap.add_argument("--roster")
    got = ap.parse_args(argv)
    if got.roster is not None:
        if not got.roster:
            raise ValueError("--roster の後に名簿の file の path が無い")
        os.environ[ROSTER] = str(Path(got.roster).expanduser().resolve())


def main() -> int:
    try:
        take_roster(sys.argv[1:])
    except ValueError as e:
        why = f"土台の入口の引数が読めない（{e}。使える引数は --roster <名簿の file> だけ）"
        notice(f"土台の plugin を入れていない: {why}。")
        print(f"✗ {why}")
        return 2
    try:
        market, _ = catalog()
        clone = Path(str(catalog_entry(market).get("installLocation") or ""))
        if not root_is_clone(market) and os.environ.get(FROM_CLONE) != "1" and (clone / "scripts" / "setup_plugins.py").is_file():
            # 入口が目録の clone の外で回った（開発の checkout から呼んだ等）: 名簿も版も clone の物なので clone の入口へ移る
            sys.stdout.flush()
            os.execve(sys.executable, [sys.executable, str(clone / "scripts" / "setup_plugins.py")],
                      dict(os.environ, **{FROM_CLONE: "1"}))
        fresh = refresh(market)
        # setup の時の main の先端は、入れる物を決める取り直しの直後に読む（入れ終わった後に読むと、その間の
        # push で記録が入れた物より新しくなり、正しい setup を「古い物を入れた」と取り違える）。取り直しと読む間に
        # push が入って食い違えば、1 度だけ取り直して揃える。
        tip_why = None
        try:
            at_setup = main_tip(market)
            if fresh and at_setup and at_setup != catalog_head(market):
                fresh = refresh(market)
                at_setup = main_tip(market)
        except kaku.Incomparable as e:  # 聞けなかった事を「記録が無い」に溶かさず名指す（記録は None＝起動の hook が「分からない」）
            at_setup, tip_why = None, str(e)
        market, names = catalog()  # 取り直した名簿を読み直す
    except ValueError as e:
        notice(f"土台の plugin を入れられなかった: {e}。核と守りの hook がこの窓で効いていない。")
        print(f"✗ {e} {ROOT_CAUSE}")
        return 2
    for n in names:
        claude("plugin", "install", f"{n}@{market}", "--scope", "user")
        claude("plugin", "update", f"{n}@{market}")  # 前の setup で入った古い物を名簿の版へ追いつかせる
    bad = []
    removed: list[str] = []
    left: list[str] = []
    if fresh:  # 取り直せなかった古い名簿で外すと、後で足された plugin を外してしまう
        try:
            removed, left = drop_gone(market, names)
        except ValueError as e:
            left = []
            bad.append(f"先端の名簿から消えた土台の plugin を照らせない（{e}）")
        if left:
            bad.append(f"先端の名簿から消えた土台の plugin を外せない: {' '.join(left)}（畳んだ見張りの hook が残る）")
    tip = catalog_head(market)
    try:
        where = listed()
        lack = [n for n in names if f"{n}@{market}" not in where]
        shas = installed_shas(market, where)
        stale = [n for n in names if n not in lack and (not tip or shas.get(n) != tip)]
        unknown = [n for n in stale if shas.get(n) is None]
    except ValueError as e:  # 入ったか・版を照らせない: 全部を「揃っていない」に置き（起動の hook が知らせる）、訳を名指す
        lack, stale, unknown = [], list(names), []
        bad.append(f"土台の plugin が入ったか・どの版かを照らせない（{e}）")
    if tip_why:
        bad.append(f"setup の時の main の先端を出所へ聞けなかった（{tip_why}）")
    if not compact_window():
        bad.append("~/.claude/settings.json に autoCompactWindow を置けなかった（文脈が大きいまま走り費用が膨らむ）")
    if not fresh:
        bad.append(f"土台の目録 {market} を出所の先端へ取り直せなかった（claude plugin marketplace update が失敗）。"
                   "前の setup の古い名簿で入れている")
    if lack:
        bad.append(f"土台の plugin が入っていない: {' '.join(lack)}（目録 {market}）")
    if stale:
        bad.append(f"土台の plugin が名簿の版 {(tip or '（分からない）')[:12]} に揃っていない: {' '.join(stale)}")
    if unknown:
        bad.append(f"入った版が分からない（入った台帳に installPath が読まれる dir と同じ行が無い）: {' '.join(unknown)}")
    lines = None
    if os.environ.get(ROSTER):
        import setup_lines  # noqa: PLC0415  名簿を渡された時だけ要る
        why, lines = setup_lines.run(claude, home(), os.environ[ROSTER])
        bad += why
    if bad:
        notice("。".join(bad) + "。その plugin の決まりと守りの hook がこの窓で古いか効いていない。")
    else:
        notice(None)
    save_state({"entry": "scripts/setup_plugins.py", "market": market, "plugins": names, "missing": lack,
                "stale": stale, "removed": removed, "left": left, "refreshed": fresh, "catalog_sha": tip, "main_at_setup": at_setup, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                **({"lines": lines} if lines is not None else {})})
    print(("✗ " + "。".join(bad) + "。 " + ROOT_CAUSE) if bad else f"✅ 土台の plugin {len(names)} 本が名簿の版 {tip[:12]} で入った")
    if lines is not None and not bad:
        print(f"✅ 名簿の別の repo の plugin {len(lines['plugins'])} 本も入った（この窓に入れない行 {len(lines['skipped'])}）")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
