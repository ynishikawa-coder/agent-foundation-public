"""PreToolUse — settings の permissions.deny（Bash の行）を、複合の命令の一つ一つにも当てる。

意図: 窓の settings に書いた deny（強制 push・main への push・根の rm -r など）を、書き方を変えただけの命令で抜けさせない。
課題: deny の行は命令の字の形で当たるので、`cd x && env git -C . push --force`・`bash -c '…'`・`git push origin +b`・
  `git -c alias.p=push p …` のように前置き・区切り・言い換えを挟むと、同じ意図の命令が素通りする。
原因: Claude Code の deny は字の形の照合で、前置き（env・nice・timeout・git -C など）を外さず、sh -c・eval の中も開かず、
  同じ働きの別の綴り（+refspec・:refspec・--mirror・push の設定の差し替え）を知らない。

働き（足すのは「今ある deny の行と同じ意図」だけ。新しく止める物は足さない）:
  1. 命令を &&・||・;・|・&・改行・$( )・` `・( )・{ } で分け（sh・bash・zsh -c と eval の中も 3 段まで開く）、頭の
     X=y・env・nice・timeout・xargs など、path・引用符付きの git、git の -C・-c・--git-dir・--work-tree を外した一つ一つに、
     deny の Bash(…) の行を Claude Code と同じ読み方（* は任意の字・末尾の「 *」「:*」は命令だけにも当たる）で当てる。
  2. 言い換えの形は、その類の行が deny に在る時だけ止める（類ごとの代表の命令に deny の行が当たるかで決める）:
     強制の push（--force*・-f・+refspec・--mirror）／削除の push（--delete・-d・:refspec・--prune）／
     その 2 つを中身を見せずに打てる形（-c・git config の alias.*・remote.*.push・remote.*.mirror、--config-env・GIT_CONFIG_*、
     send-pack、gh api の git/refs の削除・書き換え）は、強制か削除の類が在る時／main への push（行き先が main・
     refs/heads/main・main の上での HEAD と引数なしの push・--all）／根の rm -r（/tmp の外の絶対の場所・~・$HOME）。
deny の置き場: 利用者の ~/.claude（CLAUDE_CONFIG_DIR）と、窓の repo の根の .claude/settings.json・settings.local.json、
  管理者の managed-settings.json。読めない file は飛ばす（Claude Code も読めない settings は使わない）。
射程の天井: 字句の照合なので、わざと崩した形（変数・printf・| sh・python の中など）は見えない。引用符の中・heredoc の
  中身は文として切らずに通す。ただし ` ` と $( ) はシェルが二重引用符の中でも走らせるので、命令として当てる（命令の
  名を文に書く時は一重引用符か、区切り文字を引用符で閉じた heredoc で渡す）。
止められた後: 打ち方を変えて deny を避けず、止めた deny の意図とのずれから入り、その形が出た原因を細目 §3「まず構造を疑う」で
  探して直す（guard.py が止めの理由の後に同じ直しの入口を足す）。
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess

import guard_common as G

# この見張りが回る出来事と関数（guard.py がこの宣言を読んで回す＝入口の一覧に足さない）
HOOKS = {"pre": "check"}

MANAGED = ("/etc/claude-code/managed-settings.json",
           "/Library/Application Support/ClaudeCode/managed-settings.json")

# 類ごとの代表の命令。deny の行がどれかに当たる時だけ、その類の言い換えを止める（deny に無い類は止めない）。
FAMILIES = {
    "force": ("git push --force", "git push -f"),
    "delete": ("git push --delete", "git push origin --delete x", "git push origin :x"),
    "main": ("git push origin main", "git push origin HEAD:main"),
    "rm_root": ("rm -rf /", "rm -rf ~", "rm -rf $HOME"),
}


def settings_files(payload=None):
    user = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    out = [os.path.join(user, "settings.json")]
    root = G.project_dir(payload)
    if root:
        out += [os.path.join(root, ".claude", n) for n in ("settings.json", "settings.local.json")]
    return out + list(MANAGED)


def bash_denies(payload=None):
    """settings の permissions.deny の Bash(…) の中身の並び（重なりは 1 つ）。"""
    out = []
    for path in settings_files(payload):
        try:
            with open(path, encoding="utf-8") as f:
                deny = json.load(f).get("permissions", {}).get("deny") or []
        except (OSError, ValueError, AttributeError):
            continue
        for d in deny if isinstance(deny, list) else ():
            if isinstance(d, str) and d.startswith("Bash(") and d.endswith(")") and d[5:-1] not in out:
                out.append(d[5:-1])
    return out


def deny_hit(seg, pat):
    """Claude Code の Bash の決まりと同じ読み方: * は空白も含む任意の文字列（途中にも書ける）。末尾の「 *」と「:*」は
    命令だけの形にも当たる（ls * は ls にも当たる）。"""
    if pat.endswith(":*"):
        pat = pat[:-2] + " *"
    bare = pat.endswith(" *")
    if bare:
        pat = pat[:-2]
    rx = ".*".join(re.escape(p) for p in pat.split("*")) + ("(?: .*)?" if bare else "")
    return re.fullmatch(rx, seg, re.S) is not None


def families(pats):
    return {f for f, probes in FAMILIES.items() if any(deny_hit(p, pat) for p in probes for pat in pats)}


def _tick_end(s, i):
    """` の直後 i から、対になる ` の位置。"""
    k = i
    while k < len(s) and s[k] != "`":
        k += 2 if s[k] == "\\" else 1
    return min(k, len(s))


def _substs(text):
    """二重引用符と同じ読み方の文（引用符で閉じていない heredoc の中身）から、$( ) と ` ` の中の命令だけを取り出す。"""
    out, k = [], 0
    while k < len(text):
        if text[k] == "\\":
            k += 2
        elif text.startswith("$(", k) and not text.startswith("$((", k):
            got, k = _scan(text, k + 2, ")")
            out += got
            k += 1
        elif text[k] == "`":
            j = _tick_end(text, k + 1)
            out += split_cmd(text[k + 1:j])
            k = j + 1
        else:
            k += 1
    return out


def _heredoc_word(s, i):
    """<< の後ろ i から終わりの語を、シェルと同じく 1 語として読む。返すのは（引用符・\\ を外した語, 語のどこかに
    引用符か \\ が在ったか, 語の終わり）。語の一部だけの引用符（E"OF"）・\\EOF も、シェルと同じく閉じた heredoc になる。"""
    while i < len(s) and s[i] in " \t":
        i += 1
    word, quoted, q = [], False, None
    while i < len(s):
        c = s[i]
        if q:
            if c == q:
                q = None
            else:
                word.append(c)
        elif c == "\\" and i + 1 < len(s):
            quoted = True
            word.append(s[i + 1])
            i += 1
        elif c in "'\"":
            quoted, q = True, c
        elif c.isspace() or c in "<>;&|()":
            break
        else:
            word.append(c)
        i += 1
    return "".join(word), quoted, i


def _scan(cmd, i=0, close=None):
    """シェルと同じ所でだけ命令を分ける 1 か所の読み。区切り（&&・||・;・|・&・改行・( )・{ }）は引用符の外だけで切り、
    $( ) と ` ` の中は（二重引用符の中でも走るので）同じ読みで別の命令として取り出す。一重引用符の中と heredoc の中身は
    文として切らない（終わりの語に引用符の無い heredoc は、中の $( ) と ` ` だけ命令として取り出す）。終わりの語の行が
    見つからない heredoc は heredoc とみなさず、次の行から命令として読む（読み違えた時に通す側へ倒さない）。
    close=")" の時は $( の中として、対になる ) で止まり（out, その位置）を返す。"""
    out, cur, q, n, docs, depth = [], [], None, len(cmd), [], 0

    def flush():
        out.append("".join(cur))
        cur.clear()
    while i < n:
        c = cmd[i]
        if q == "'":
            cur.append(c)
            q = None if c == "'" else q
            i += 1
        elif c == "\\" and i + 1 < n:
            cur.append(cmd[i:i + 2])
            i += 2
        elif cmd.startswith("$(", i) and not cmd.startswith("$((", i):
            got, i = _scan(cmd, i + 2, ")")
            out += got
            i += 1
        elif c == "`":
            j = _tick_end(cmd, i + 1)
            out += split_cmd(cmd[i + 1:j])
            i = j + 1
        elif q == '"':
            cur.append(c)
            q = None if c == '"' else q
            i += 1
        elif c in "'\"":
            q = c
            cur.append(c)
            i += 1
        elif cmd.startswith("<<", i) and not cmd.startswith("<<<", i):
            strip = cmd.startswith("<<-", i)
            word, quoted, j = _heredoc_word(cmd, i + 2 + strip)
            if word:
                docs.append((word, quoted, strip))
            cur.append(cmd[i:j])
            i = j
        elif c == "\n" and docs:
            flush()
            i += 1
            for delim, quoted, strip in docs:
                k, body = i, []
                while k < n:
                    e = cmd.find("\n", k)
                    e = n if e < 0 else e
                    line, k = cmd[k:e], e + 1
                    if (line.lstrip("\t") if strip else line) == delim:
                        break
                    body.append(line)
                else:
                    break   # 終わりの語の行が無い＝読み違えの恐れ。次の行から命令として読む
                i = k
                if not quoted:
                    out += _substs("\n".join(body))
            docs = []
        elif close and c == "(":
            depth += 1
            flush()
            i += 1
        elif close and c == ")":
            if depth == 0:
                flush()
                return out, i
            depth -= 1
            flush()
            i += 1
        elif c in ";|&\n(){}":
            flush()
            i += 1
        else:
            cur.append(c)
            i += 1
    flush()
    return (out, n) if close else out


def split_cmd(cmd):
    """命令を一つ一つの文字列に分ける（読みは _scan の 1 か所）。"""
    return _scan(cmd)


# 前置きの命令と、次の語を値に取るその命令の旗。同じ字でも命令で意味が違う（timeout -s は値を取り caffeinate -s は取らない）。
# 値を = でしか取らない旗（xargs --replace[=R]）は入れない＝入れると後ろの命令の頭を値と読む
WRAPPERS = {
    "env": "-[i0v]*[uCa]|--unset|--chdir|--argv0", "timeout": "-s|-k|--signal|--kill-after", "exec": "-a", "nice": "-n|--adjustment",
    "ionice": "-c|-n|--class|--classdata", "stdbuf": "-i|-o|-e|--input|--output|--error", "caffeinate": "-t|-w",
    "xargs": "-I|-a|-s|-n|-P|-L|-d|-E|--arg-file|--max-args|--max-procs|--max-chars|--delimiter",
    "time": "-o|-f|--output|--format", "command": "", "nohup": "", "builtin": "",
}
WRAPPED = re.compile(r"^(?:\S*/)?(?:%s)\s+" % "|".join(
    r"%s(?:\s+(?:%s-\S*))*" % (w, r"(?:%s)\s+\S+|" % f if f else "") for w, f in WRAPPERS.items()))
SHELLS = ("sh", "bash", "zsh", "dash", "ksh", "fish", "eval")


def segments(cmd, depth=0):
    """命令を一つ一つに分ける（split_cmd）。sh -c・bash -c・eval の中も開く。"""
    out = []
    for seg in split_cmd(cmd):
        seg = raw = " ".join(seg.split())
        if not seg:
            continue
        prev = None
        while prev != seg:   # 頭の X=y・env・nice など、path・引用符付きの git、git の -C・-c・--git-dir を外す
            prev = seg
            seg = WRAPPED.sub("", seg)
            seg = re.sub(r"^([A-Za-z_][A-Za-z0-9_]*=\S*|!|--?[A-Za-z][\w-]*(=\S+)?|-?\d+(\.\d+)?[smhd]?)\s+", "", seg)
            seg = re.sub(r"^(?:\\|['\"])?(?:\S*/)?git(?:['\"])?(?=\s|$)", "git", seg)
            seg = re.sub(r"^git\s+((-C|-c)\s+\S+|--(git-dir|work-tree|namespace|exec-path)(=\S+|\s+\S+)|"
                         r"--no-pager|--bare|--literal-pathspecs)\s+", "git ", seg)
        out += [seg] if seg == raw else [seg, raw]   # 外す前の形も残す（-c の設定・GIT_CONFIG_* の前置きを見失わない）
        try:
            tok = shlex.split(seg)
        except ValueError:
            tok = []
        if depth < 3 and tok and os.path.basename(tok[0]) in SHELLS:
            if tok[0] == "eval":
                inner = " ".join(tok[1:])
            else:                       # -lc・-cx も -c。中身はその後ろの、旗でない最初の語
                at = next((i for i, t in enumerate(tok) if re.match(r"^-[A-Za-z]*c[A-Za-z]*$", t)), len(tok))
                inner = next((t for t in tok[at + 1:] if not re.match(r"^[-+]\w*$", t)), "")
            out += segments(inner, depth + 1)
    return out


SEPS = re.compile(r"^[();|&\n]+$")
REDIR = re.compile(r"^[0-9]*[<>][<>&|]*$|^&>>?$")


def words(seg):
    """命令を語に分ける。&&・;・|・( )・改行などの区切りは 1 語として残す（引用符の中は崩さない）。"""
    try:
        lx = shlex.shlex(seg, posix=True, punctuation_chars="();<>|&\n")
        lx.whitespace = " \t\r"
        lx.whitespace_split = True
        return list(lx)
    except ValueError:
        return seg.split()


def until_sep(args):
    """命令の区切りの前までの引数。リダイレクト（>・2>&1・< など）は記号と行き先だけ読み飛ばす。"""
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
            continue
        if REDIR.match(a):
            skip = True
            continue
        if SEPS.match(a):
            break
        out.append(a)
    return out


GIT_PUSH_CONFIG = re.compile(r"^(alias\.|remote\..*\.(push|mirror)\b)", re.I)   # push.* に強制・削除の働きは無い
GIT_OPT_ARG = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix",
               "--config-env", "--list-cmds", "--attr-source")


def git_push_hit(seg):
    """強制・削除の push と、それを中身を見せずに打てる形なら (類, 理由)。類は force・delete・either。"""
    tok = words(seg)
    for i, t in enumerate(tok):
        name = os.path.basename(t.lstrip("\\"))
        if name == "git-send-pack":
            return "either", name
        if name not in ("git", "git-push"):
            continue
        j = i + 1
        if name == "git":
            while j < len(tok) and tok[j].startswith("-") and tok[j] != "--":
                o = tok[j]
                val = o[2:] if o.startswith("-c") and o != "-c" else (tok[j + 1] if o == "-c" and j + 1 < len(tok) else "")
                if o.startswith("--config-env") or GIT_PUSH_CONFIG.match(val):
                    return "either", (o if o != "-c" else "-c " + val)
                j += 2 if (o in GIT_OPT_ARG) else 1
            sub_cmd, j = (tok[j] if j < len(tok) else ""), j + 1
        else:
            sub_cmd = "push"
        args = until_sep(tok[j:])
        if sub_cmd == "send-pack":
            return "either", "send-pack"
        if sub_cmd == "config" and any(GIT_PUSH_CONFIG.match(a) for a in args):
            return "either", "git config " + next(a for a in args if GIT_PUSH_CONFIG.match(a))
        if sub_cmd != "push":
            continue
        for a in args:
            if a == "--mirror" or a.startswith("--force") or a.startswith("+"):
                return "force", a
            if a in ("--prune", "--delete") or (a.startswith(":") and len(a) > 1):
                return "delete", a
            m = re.match(r"^-([A-Za-z]+)$", a)
            if m and "f" in m.group(1):
                return "force", a
            if m and "d" in m.group(1):
                return "delete", a
    if "gh" in tok and "api" in tok and (re.search(r"git/refs", seg) and re.search(r"delete|patch", seg, re.I)
                                         or re.search(r"deleteRef|updateRef", seg)):
        return "either", "gh api（refs の削除・書き換え）"
    if re.search(r"(^|\s)GIT_CONFIG_(PARAMETERS|COUNT|KEY_\d+)=", seg):
        return "either", "GIT_CONFIG_*（環境変数で git の設定を変える形）"
    return None


MAIN = "main"
PUSH_OPT_ARG = ("--repo", "-o", "--push-option", "--receive-pack", "--exec")


def current_branch(cwd):
    try:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        r = subprocess.run(["git", "-C", cwd or ".", "symbolic-ref", "--quiet", "--short", "HEAD"],
                           capture_output=True, text=True, timeout=5, env=env)
        return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def push_main_hit(seg, cwd=None):
    """git push の行き先に main があれば理由。リモートの名前によらない。"""
    tok = words(seg)
    for i, t in enumerate(tok):
        name = os.path.basename(t.lstrip("\\"))
        if name not in ("git", "git-push"):
            continue
        j, where = i + 1, cwd
        if name == "git":
            while j < len(tok) and tok[j].startswith("-") and tok[j] != "--":
                if tok[j] == "-C" and j + 1 < len(tok):   # git -C <場所> push: 今の枝はその場所で見る
                    where = os.path.join(cwd or ".", os.path.expanduser(tok[j + 1]))
                j += 2 if tok[j] in GIT_OPT_ARG else 1
            if j >= len(tok) or tok[j] != "push":
                continue
            j += 1
        pos, k, args, repo_opt = [], 0, until_sep(tok[j:]), False
        while k < len(args):
            a = args[k]
            if a in ("--all", "--branches"):
                return a
            if a == "--repo" or a.startswith("--repo="):
                repo_opt = True
            if a in PUSH_OPT_ARG:
                k += 2
                continue
            if not a.startswith("-"):
                pos.append(a)
            k += 1
        refs = pos if repo_opt else pos[1:]   # --repo で送り先を渡すと、並べた語は全部 refspec
        here = None
        if not refs:   # 引数なし・リモートだけ: 今の枝を送る
            if current_branch(where) == MAIN:
                return "今の枝（main）を送る push"
            continue
        for r in refs:
            src, colon, dst = r.lstrip("+").partition(":")
            dst = dst if colon else src
            if dst in ("HEAD", "@"):
                here = here or current_branch(where)
                dst = here or ""
            if re.sub(r"^(refs/)?heads/", "", dst) == MAIN:
                return r
    return None


RM_SAFE = "/tmp/"


def rm_root_hit(seg):
    """rm の -r で、絶対の場所・家の場所（/・/*・~・$HOME）を消す形なら理由。作業用の一時フォルダ（/tmp の下）は通す。"""
    tok = until_sep(words(seg))
    while tok and tok[0] in ("command", "exec", "builtin", "nohup", "time", "env", "sudo", "nice"):
        tok = tok[1:]
    if not tok or os.path.basename(tok[0]) != "rm":
        return None
    opts = [a for a in tok[1:] if a.startswith("-") and a not in ("-", "--")]
    if not any(re.match(r"^-[A-Za-z]*[rR]", o) or o == "--recursive" for o in opts):
        return None
    for a in tok[1:]:
        if a.startswith("-"):
            continue
        if re.match(r"^(~|\$HOME\b|\$\{HOME\})", a):
            return a
        if a.startswith("/"):
            parts = a.split("/")
            if ".." in parts or not a.startswith(RM_SAFE) or any("*" in x for x in parts[:3]) \
                    or len([x for x in parts if x]) < 2:
                return a
    return None


def judge(cmd, pats, cwd=None):
    """止めるなら理由、通すなら ""。pats は deny の Bash(…) の中身の並び。"""
    on = families(pats)
    for seg in segments(cmd):   # 引用符・heredoc の中の文は分けた片に命令として出てこない
        hit = git_push_hit(seg)
        if hit and (hit[0] in on or (hit[0] == "either" and on & {"force", "delete"})):
            return "git push の強制・削除（%s）は、この窓の deny と同じ意図の命令です: %s" % (hit[1], seg)
        hit = push_main_hit(seg, cwd) if "main" in on else None
        if hit:
            return "main への push（%s）は、この窓の deny と同じ意図の命令です（枝を切って PR で入れる）: %s" % (hit, seg)
        hit = rm_root_hit(seg) if "rm_root" in on else None
        if hit:
            return ("rm -r で作業用の一時フォルダ（/tmp の下）の外の絶対の場所・家の場所（%s）を消す命令は、この窓の deny と"
                    "同じ意図の命令です（repo の中は相対の path で）: %s" % (hit, seg))
        for pat in pats:   # deny の * は区切りをまたがないよう、分けた片に当てる
            if deny_hit(seg, pat):
                return "settings の deny（Bash(%s)）に当たる命令です: %s" % (pat, seg)
    return ""


def check(data, vals):
    """止めるなら理由、通すなら ""。"""
    if data.get("tool_name") != "Bash":
        return ""
    ti = data.get("tool_input")
    cmd = ti.get("command") if isinstance(ti, dict) else None
    if not isinstance(cmd, str) or not cmd.strip():
        return ""
    pats = bash_denies(data)
    if not pats:
        return ""
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) and data.get("cwd") else None
    why = judge(cmd, pats, cwd)
    return ("[deny の言い換え] " + why + "\n進め方: deny を避ける打ち方を探さず、要るなら deny を外せる人に聞く（核 §1）。") if why else ""
