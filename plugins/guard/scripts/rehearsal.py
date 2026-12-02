"""PostToolUse — 本番の前の「書かない試し」を回した手と、その旗を道具に足した手を、隣に名指しで知らせる。

意図: 確かめは本番の実のデータで行い、間違いは本番で直す（核 §3・細目 §3「本番で確かめる」）。
課題: 書かない試しの旗で回し、仮の値や作り物のデータで通した結果を「確かめた」と報告し、本番の誤りが残った。
原因: 試しの旗（--dry-run など）を持つ道具と、それを回す手順が土台と各 repo に在り、試しが確かめの代わりに使えた。

1 段目（CONTRIBUTING §8）: 使う側に試しの旗の道具と手順が残る間は止めず知らせる。使う側に残った形は古い形の一覧
（plugins/core/古い形.json の行 trial-flag）が起動の時に名指す。使う側から消えたのを kaku.py olds で確かめたら、
2 段目でこの見張りを pre（止める）へ替える。
知らせる: ① Bash で repo の script（python・node・bash などで path を回す形か ./ ../ の形）を試しの旗つきで回した時
  ② 道具の file（.py・.js・.ts・.sh など）へ試しの旗の定義（add_argument・option・case の枝）を書いた時
試しの旗: --dry-run・--dryrun・--no-write・--rehearsal・--試し…・--書かない…（_ と - の違いも同じ）
通す: git・npm・kubectl など repo の外の道具が自分で持つ旗（/usr/bin/git のような絶対 path も）、`python -m <mod>` の形、
  引用符の中・heredoc の本文の語（commit の文や文書に旗の名を書くのは回す手でない）。
射程の外（正直に書く）: 仮の値で回す・作り物のデータで端から端まで通すは形で見分けられない＝核と細目 §3 の決まりで持つ。
判定できない時は知らせない（1 つの不具合で作業を乱さない）。
"""
from __future__ import annotations

import os
import re
import shlex

FLAG = r"--?(?:dry[-_]?run|no[-_]?write|rehearsal|試し[^\s\"'`=)|]*|書かない[^\s\"'`=)|]*)"
FLAG_RE = re.compile(r"^" + FLAG + r"(?:=.*)?$", re.I)
# 旗の定義の形: add_argument("-n", "--dry-run" …)／.option("--dry-run" …)／add_option(…)／sh の case の枝
DEF_RE = re.compile(
    r"(?:add_argument|add_option|\.option|click\.option)\s*\(\s*(?:[\"'][^\"']*[\"']\s*,\s*)*[\"'`]" + FLAG + r"[\"'`]"
    r"|^\s*(?:[\w\"'*|-]+\|)?\"?" + FLAG + r"\"?(?:\|[^)]*)?\)", re.I | re.M)
CODE_EXT = re.compile(r"\.(py|[cm]?js|jsx|tsx?|sh|bash|rb|go)$", re.I)
RUNNERS = {"python", "python3", "node", "bash", "sh", "zsh", "deno", "bun", "ruby", "tsx", "ts-node"}
PREFIX = {"sudo", "env", "timeout", "nice", "time", "exec"}
WRITE_TOOLS = {"Write", "Edit", "MultiEdit"}
CONTENT_KEYS = ("content", "new_string")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([\w-]+)\1")

# この見張りが回る出来事と関数（guard.py がこの宣言を読んで回す＝入口の一覧に足さない）
HOOKS = {"post": "notice"}


def _drop_heredocs(cmd):
    """heredoc の本文の行を落とす（本文は命令でなく、渡す字）。"""
    out, end = [], None
    for line in cmd.split("\n"):
        if end is not None:
            if line.strip() == end:
                end = None
            continue
        out.append(line)
        m = HEREDOC.search(line)
        if m:
            end = m.group(2)
    return "\n".join(out)


def segments(cmd):
    """命令を ; | & 改行で切る。引用符の中と \\ の後の字では切らない。"""
    segs, cur, q, i = [], [], "", 0
    s = _drop_heredocs(cmd)
    while i < len(s):
        c = s[i]
        if c == "\\" and q != "'" and i + 1 < len(s):
            cur.append(s[i:i + 2])
            i += 2
            continue
        if q:
            q = "" if c == q else q
        elif c in "'\"":
            q = c
        elif c in ";|&\n":
            segs.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(c)
        i += 1
    segs.append("".join(cur))
    return [x.strip() for x in segs if x.strip()]


def _words(seg):
    try:
        return shlex.split(seg, comments=True)
    except ValueError:
        return seg.split()


def _runs_repo_script(words):
    """語の並びが repo の script を回す形なら True（git・npm など外の道具の旗は見ない）。"""
    i = 0
    while i < len(words) and (re.fullmatch(r"\w+=.*", words[i]) or words[i] in PREFIX or re.fullmatch(r"-\w+|\d+[smh]?", words[i])):
        i += 1
    if words[i:i + 2] == ["uv", "run"]:
        i += 2
    elif words[i:i + 1] == ["npx"] and words[i + 1:i + 2] in (["tsx"], ["ts-node"]):
        i += 1
    if i >= len(words):
        return False
    head = words[i]
    base = os.path.basename(head)
    if re.fullmatch(r"python3(\.\d+)?|python", base) or base in RUNNERS:
        if "-m" in words[i + 1:i + 3] or "-c" in words[i + 1:i + 3]:
            return False
        rest = [w for w in words[i + 1:] if not w.startswith("-")]
        return bool(rest) and ("/" in rest[0] or bool(CODE_EXT.search(rest[0])))
    if head.startswith(("./", "../")):
        return True
    return "/" in head and bool(CODE_EXT.search(head))     # 絶対 path・~/ も、道具の file の形だけ repo の script と読む


def check_bash(cmd):
    for seg in segments(cmd):
        words = _words(seg)
        flags = [w for w in words if FLAG_RE.match(w)]
        if flags and _runs_repo_script(words):
            return reason("回した命令: " + seg, flags[0])
    return ""


def _payload(ti):
    parts = [ti[k] for k in CONTENT_KEYS if isinstance(ti.get(k), str)]
    for e in ti.get("edits") or []:
        if isinstance(e, dict):
            parts += [e[k] for k in CONTENT_KEYS if isinstance(e.get(k), str)]
    return "\n".join(parts)


def reason(where, flag):
    return (
        "[guard] 本番の前の書かない試し（旗 {}）を見つけた（知らせるだけ・止めていない）。\n"
        "  {}\n"
        "確かめは本番の実のデータで行い、間違いは本番で直す（核 §3・細目 §3「本番で確かめる」）。試しの結果を「確かめた」と言わない。\n"
        "進め方:\n"
        "  ① 欠けた値は元の資料で確かめて本番へ書いてから、旗無しで本番を回す（元が無ければ止めて持ち主に聞く）\n"
        "  ② 結果は過去の実の結果と照らし、違えば本番で直してもう一度回す\n"
        "  ③ 社外へ送る前に人に見せたい時は、組んだ文面そのものを見せる（送る命令を試しで回さない）\n"
        "  ④ 試しの旗とそれを回す手順は畳む（古い形の一覧の行 trial-flag）"
    ).format(flag, where)


def notice(data, vals):
    """知らせるなら文、無ければ ""。"""
    tool = str(data.get("tool_name") or "")
    ti = data.get("tool_input")
    if not isinstance(ti, dict):
        return ""
    if tool == "Bash":
        cmd = ti.get("command")
        return check_bash(cmd) if isinstance(cmd, str) else ""
    if tool not in WRITE_TOOLS:
        return ""
    path = str(ti.get("file_path") or "")
    if not CODE_EXT.search(path):
        return ""
    m = DEF_RE.search(_payload(ti))
    if not m:
        return ""
    flag = re.search(FLAG, m.group(0), re.I).group(0)
    return reason("書いた file: " + path, flag)
