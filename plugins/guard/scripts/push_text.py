"""push の前に、送る中身の秘密と顧客の語を照らす見張り。環境変数 AF_PUSH_GUARD_BUNDLE_ENV を置いた窓だけで働く。

意図: 秘密・顧客の語を、GitHub に届く前に止める（push した物は消しても履歴に残る）。
AF_PUSH_GUARD_BUNDLE_ENV は「顧客の語の束（pct1.…）を持つ環境変数の名」。値そのものは入れない。無い窓では何も置かず何も止めない。

3 つの口:
  start（SessionStart）… git の pre-push の hook を置き、全体の core.hooksPath を向ける（repo の .git/hooks は中継で呼び継ぐ）。
  pre（PreToolUse）   … hook を通らない打ち方（--no-verify・core.hooksPath の付け替え・send-pack など）と、MCP で file を
                        直に書く道具の中身（git を通らない）を見る。
  --git-pre-push      … git が呼ぶ本体。送る commit の足した行・commit の説明・file の名・枝の名を照らす。
照らす部品（秘密の形・語の照らし）の正本は public-guard/guard.py。ここに形を写さない。照らせない時は通さず止める。
見えない物: hook を外す打ち方を変数・script の中に隠した形、注釈つき tag の説明。手元の path への push は照らさない（外へ出ない）。
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys

import deny_segments as D
import guard_common as G

HOOKS = {"pre": "check", "start": "install"}

ENV = "AF_PUSH_GUARD_BUNDLE_ENV"
OK_MARK = "PUSH-TEXT-OK"
SHOWN = 12
MCP_WRITE = ("push_files", "create_or_update_file")
HOW = ("直し方: 当たった所を書き直し、その commit ごと作り直す（消す commit を足しても履歴に残る）。もう push 済みの秘密は、消す前に"
       "鍵を作り直す。")
# 全体の core.hooksPath を向けると repo の .git/hooks が走らなくなるので、同じ名の物へ中継する
CHAIN = ("applypatch-msg", "pre-applypatch", "post-applypatch", "pre-commit", "pre-merge-commit", "prepare-commit-msg",
         "commit-msg", "post-commit", "pre-rebase", "post-checkout", "post-merge", "post-rewrite", "sendemail-validate",
         "post-index-change", "pre-receive", "update", "post-receive", "post-update", "proc-receive", "push-to-checkout")
CHAIN_SH = """#!/bin/sh
# 土台の guard（push_text.py）が置いた中継: その repo の .git/hooks の同じ名を呼ぶ
h="$(git rev-parse --git-common-dir 2>/dev/null)/hooks/$(basename "$0")"
[ -x "$h" ] && exec "$h" "$@"
exit 0
"""
PRE_PUSH_SH = """#!/bin/sh
# 土台の guard（push_text.py）が置いた pre-push: 印が返った時だけ通し、その repo の .git/hooks/pre-push を呼び継ぐ
in=$(cat)
out=$(printf '%%s\\n' "$in" | python3 %s --git-pre-push "$@")
rc=$?
if [ $rc -ne 0 ] || [ "$out" != "%s" ]; then
  [ -n "$out" ] && printf '%%s\\n' "$out" >&2
  echo "push の前の照らし（土台の guard の push_text）が通さない（exit $rc）" >&2
  exit 1
fi
h="$(git rev-parse --git-common-dir 2>/dev/null)/hooks/pre-push"
if [ -x "$h" ]; then printf '%%s\\n' "$in" | "$h" "$@" || exit 1; fi
exit 0
"""


class Unreadable(Exception):
    """照らせない（＝当たりが無いと言えない）。"""


def on():
    return bool(os.environ.get(ENV, "").strip())


def _git(repo, *args, timeout=100):
    try:
        r = subprocess.run(["git", "-C", repo, "-c", "core.quotePath=false", *args], capture_output=True, text=True, errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        raise Unreadable("git %s が走りきらない（%s）" % (args[0], type(e).__name__))
    return r


# ── 照らす ──
def _tools():
    """(公開の検査の module, 顧客の語の束)。どちらか欠ければ Unreadable。"""
    path = G.foundation_file(os.path.join("public-guard", "guard.py"))
    if not path:
        raise Unreadable("照らす部品（土台の public-guard/guard.py）が見つからない" + G.miss_note())
    pg = G.load_module("af_push_text_public_guard", path)
    name = os.environ.get(ENV, "").strip()
    if not name:
        raise Unreadable("環境変数 %s が無い" % ENV)
    try:
        return pg, pg.decode_bundle(os.environ.get(name, ""))
    except ValueError as e:      # 理由に値は入らない（decode_bundle の約束）
        raise Unreadable("%s が指す環境変数 %s の束を読めない: %s" % (ENV, name, e))


def scan(items):
    """[(在り処, [(行番号, 行)])] を照らし、当たりの札の並びを返す。語・行の中身は返さない。"""
    pg, bundle = _tools()
    words = pg.customer_words()

    def labels(text):
        return pg.secret_labels(text) + (["顧客の語"] if pg.customer_hits("", text, words, bundle) else [])

    out = []
    for i, (where, lines) in enumerate(items, 1):
        if labels(where):       # 名そのものが当たる時は、名を出さない
            where = "%d 番目の物（名に置けない語がある）" % i
            out.append("%s: 名" % where)
        whole = labels("\n".join(t for _, t in lines))
        if not whole:
            continue
        near = ["%s:%d: %s" % (where, n, lb) for n, t in lines for lb in labels(t)]
        out += near or ["%s: %s" % (where, lb) for lb in whole]     # 行をまたぐ当たりは file の名だけ
    return out


def _report(found):
    more = ["- （ほか %d 件）" % (len(found) - SHOWN)] if len(found) > SHOWN else []
    return "\n".join(["[guard] 送る中身に、外へ出せない物がある（まだ送っていない）:"] + ["- " + f for f in found[:SHOWN]] + more + [HOW])


def _unread(why):
    return "[guard] push の前の照らしができない（%s）。秘密・顧客の語が無いと言えないので止める。直してから送る。" % why


def added(repo, tips, remote):
    """まだ remote に無い commit の [(path, [(行番号, 足した行)])] と commit の説明。"""
    rng = [*tips, "--not", "--remotes=" + remote]
    # --text: NUL を含む file も行で出す。-m: merge commit で足した行も出す
    log = _git(repo, "log", "-p", "--text", "-m", "--no-color", "--no-ext-diff", "--no-textconv", "--format=", "-U0", *rng)
    msg = _git(repo, "log", "--format=%B", *rng)
    # 名は別に取る（空の file・中身の変わらない改名は、差分の行に名が出ない）。消した file の名は送る物でないので外す
    name = _git(repo, "log", "--name-only", "-z", "-m", "--diff-filter=d", "--format=", *rng)
    for r in (log, msg, name):
        if r.returncode != 0:
            raise Unreadable("送る中身を読む git log が落ちた（exit %d）" % r.returncode)
    files = {f.strip("\n"): [] for f in name.stdout.split("\0") if f.strip("\n")}
    path, n, head = "", 0, False
    for ln in log.stdout.split("\n"):
        if ln.startswith("diff --git "):    # file の頭の間だけ "+++ " を名と読む（中身の "++ …" を名と読まない）
            head = True
        elif head and ln.startswith("+++ "):
            path = ln[4:].strip('"').removeprefix("b/")
        elif ln.startswith("@@"):
            head = False
            m = re.search(r"\+(\d+)", ln)
            n = int(m.group(1)) if m else 0
        elif not head and ln.startswith("+"):
            files.setdefault(path, []).append((n, ln[1:]))
            n += 1
    return list(files.items()) + [("commit の説明", list(enumerate(msg.stdout.split("\n"), 1)))]


def git_pre_push(argv, stdin):
    """git の pre-push の口。止める理由か ""。argv は [remote の名, URL]、stdin は送る ref の行。"""
    if len(argv) < 2:
        raise Unreadable("pre-push の引数（remote・URL）が無い")
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR"):
        os.environ.pop(k, None)
    remote, url = argv[0], argv[1]
    if url.startswith(("/", "file://", ".")) or os.path.exists(url):
        return ""
    tips, names = [], []
    for ln in stdin.splitlines():
        if not ln.strip():
            continue
        part = ln.split()
        if len(part) != 4:
            raise Unreadable("pre-push の入力の行の形が違う")
        if set(part[1]) == {"0"}:      # 枝を消す push は中身を送らない
            continue
        tips.append(part[1])
        names.append((1, part[2]))
    if not tips:
        return ""
    found = scan(added(os.getcwd(), tips, remote) + [("送り先の枝の名", names)])
    return _report(found) if found else ""


# ── hook を置く ──
def hook_dir():
    return os.path.join(os.path.expanduser("~"), ".config", "agent-foundation", "git-hooks")


def _write_if(path, body):
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == body and os.access(path, os.X_OK):
                return
    except OSError:
        pass
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(body)
    os.chmod(tmp, 0o755)
    os.replace(tmp, path)      # 書きかけを hook として走らせない


def _place():
    """hook を今の版で置き直し、全体の core.hooksPath を向ける。"""
    d = hook_dir()
    try:
        os.makedirs(d, exist_ok=True)
        _write_if(os.path.join(d, "pre-push"), PRE_PUSH_SH % (shlex.quote(os.path.abspath(__file__)), OK_MARK))
        for name in CHAIN:
            _write_if(os.path.join(d, name), CHAIN_SH)
    except OSError as e:
        raise Unreadable("hook を %s に置けない（%s）" % (d, type(e).__name__))
    if _git("/", "config", "--global", "--get", "core.hooksPath", timeout=10).stdout.strip() != d:
        if _git("/", "config", "--global", "core.hooksPath", d, timeout=10).returncode != 0:
            raise Unreadable("全体の core.hooksPath を書けない")
    return d


def install(data, vals):
    if not on():
        return ""
    try:
        _place()
    except Unreadable as e:
        return "[guard] push の前の照らしの hook を置けなかった（%s）。直るまで push は止まる。" % e
    return ""


# ── hook を通らない打ち方 ──
SKIP_VERIFY = re.compile(r"^--no-v(e(r(i(f(y)?)?)?)?)?$")
CONFIG_READ = {"--get", "--get-all", "--get-regexp", "-l", "--list", "get", "list"}
PREFIX = ("env", "export", "command", "exec", "nohup", "time", "!", "declare", "sudo")


def _assigns(tok):
    """命令の頭に付く NAME=値 の NAME の並び（env・export の後も）。"""
    out = []
    for t in tok:
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=", t)
        if m:
            out.append(m.group(1))
        elif t not in PREFIX and not t.startswith("-"):
            break
    return out


def _git_sub(tok):
    """(git の全体の引数, サブコマンド, その引数) か None。"""
    for i, t in enumerate(tok):
        if os.path.basename(t.lstrip("\\")) != "git":
            continue
        j = i + 1
        while j < len(tok) and tok[j].startswith("-"):
            j += 2 if tok[j] in D.GIT_OPT_ARG else 1
        return tok[i + 1:j], (tok[j] if j < len(tok) else ""), D.until_sep(tok[j + 1:])
    return None


def bypass(cmd):
    """(止める理由か "", push が在るか, push が立ちうる dir の並び)。"""
    push, home, dirs, why = False, False, [], ""
    for seg in D.segments(cmd):
        tok = D.words(seg)
        names = _assigns(tok)
        if any(n.startswith("GIT_CONFIG") for n in names):
            why = why or "GIT_CONFIG で始まる環境変数（git の設定を外から足し替える）"
        home = home or any(n in ("HOME", "XDG_CONFIG_HOME") for n in names)
        if tok[:1] == ["cd"] and len(tok) > 1:
            dirs.append(tok[1])
        got = _git_sub(tok)
        if not got:
            continue
        opts, sub, args = got
        dirs += [opts[k + 1] for k, o in enumerate(opts[:-1]) if o == "-C"]
        alias = any(re.match(r"alias\.%s=.*\bpush\b" % re.escape(sub), o) for o in opts) if sub else False
        if sub in ("send-pack", "http-push"):
            why = why or "%s（pre-push の hook を通らない送り方）" % sub
        if any("core.hookspath" in o.lower() for o in opts) or (
                sub == "config" and any("core.hookspath" in a.lower() for a in args) and not CONFIG_READ & set(args)
                and (len(args) > 1)):
            why = why or "core.hooksPath を変える（照らしの hook を外す）"
        if sub == "push" or alias or sub.startswith(("$", "`")):
            push = True
            if any(SKIP_VERIFY.match(a) for a in args):
                why = why or "push の --no-verify（pre-push の照らしを飛ばす）"
    if push and home:
        why = why or "push と同じ命令で HOME を変える（全体の git の設定が読まれない）"
    return why, push, dirs


def _hook_missing(d, cwd, dirs):
    """push が立ちうる所で、照らしの hook が効いていない所の理由か ""。"""
    for p in [cwd] + [os.path.join(cwd, os.path.expanduser(x)) for x in dirs]:
        if not os.path.isdir(p):
            continue                    # 変数など字から決められない所。hook は全体の設定で効く
        cur = _git(p, "config", "--get", "core.hooksPath", timeout=10).stdout.strip()
        if cur != d:
            return "%s では repo の設定の core.hooksPath（%s）が勝ち、照らしの hook を通らない。repo の設定から消してから push する" % (p, cur)
    return ""


def _mcp_items(name, ti):
    if not any(name == n or name.endswith("__" + n) for n in MCP_WRITE):
        return None
    files = ti.get("files") if isinstance(ti.get("files"), list) else [ti]
    out = []
    for f in files:
        if not isinstance(f, dict) or not isinstance(f.get("content"), str):
            raise Unreadable("書く file の中身を読めない形")
        out.append((str(f.get("path") or "（名なし）"), list(enumerate(f["content"].split("\n"), 1))))
    return out + [("枝の名", [(1, str(ti.get("branch") or ""))])]


def check(data, vals):
    """止めるなら理由、通すなら ""。"""
    ti = data.get("tool_input")
    if not on() or not isinstance(ti, dict):
        return ""
    try:
        items = _mcp_items(str(data.get("tool_name") or ""), ti)
        if items is not None:
            found = scan(items)
            return _report(found) if found else ""
        cmd = ti.get("command")
        if data.get("tool_name") != "Bash" or not isinstance(cmd, str) or "git" not in cmd.lower():
            return ""
        why, push, dirs = bypass(cmd)
        if why:
            return "[guard] push の前の照らしを通らない打ち方なので止めた: %s。付けずに、字のまま打つ。" % why
        if push:
            miss = _hook_missing(_place(), data.get("cwd") or os.getcwd(), dirs)
            return "[guard] " + miss if miss else ""
    except Unreadable as e:
        return _unread(e)
    return ""


def main(argv):
    if argv[:1] != ["--git-pre-push"]:
        sys.stderr.write("使い方: push_text.py --git-pre-push <remote> <URL>（git の pre-push の hook が呼ぶ）\n")
        return 2
    try:
        why = git_pre_push(argv[1:], sys.stdin.read())
    except Exception as e:      # noqa: BLE001  壊れたら通さない（理由に中身を出さない）
        why = _unread(e if isinstance(e, Unreadable) else "途中で壊れた: %s" % type(e).__name__)
    print(why or OK_MARK)
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
