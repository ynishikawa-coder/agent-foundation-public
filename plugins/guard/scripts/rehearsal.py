"""PreToolUse — 本番の前の「書かない試し」を回す手と、その旗を道具に足す手を止める。

意図: 確かめは本番の実のデータで行い、間違いは本番で直す（核 §3・細目 §3「本番で確かめる」）。
課題: 書かない試しの旗で回し、仮の値や作り物のデータで通した結果を「確かめた」と報告し、本番の誤りが残った。
原因: 試しの旗（--dry-run など）を持つ道具と、それを回す手順が土台と各 repo に在り、試しが確かめの代わりに使えた。

止める: ① Bash で repo の script（python・node・bash などで path を回す形か ./ の形）を試しの旗つきで回す時
  ② 道具の file（.py・.js・.ts・.sh など）へ試しの旗の定義（add_argument・option・case の枝）を書く時
試しの旗: --dry-run・--dryrun・--no-write・--rehearsal・--試し…・--書かない…（_ と - の違いも同じ）
通す: git・npm など repo の外の道具が自分で持つ旗（例 `git push --dry-run`）、`python -m <mod>` の形、文書の中の語。
射程の外（正直に書く）: 仮の値で回す・作り物のデータで端から端まで通すは形で見分けられない＝核と細目 §3 の決まりで持つ。
判定できない時は通す（1 つの不具合で書き込みを止めない）。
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

# この見張りが回る出来事と関数（guard.py がこの宣言を読んで回す＝入口の一覧に足さない）
HOOKS = {"pre": "check"}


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
    if i < len(words) and words[i] == "uv" and words[i + 1:i + 2] == ["run"]:
        i += 2
    if i >= len(words):
        return False
    head = words[i]
    base = os.path.basename(head)
    if re.fullmatch(r"python3(\.\d+)?|python", base) or base in RUNNERS:
        rest = [w for w in words[i + 1:] if not w.startswith("-")]
        if "-m" in words[i + 1:i + 3] or "-c" in words[i + 1:i + 3]:
            return False
        return bool(rest) and ("/" in rest[0] or bool(CODE_EXT.search(rest[0])))
    return head.startswith(("./", "../", "/", "~/")) or ("/" in head and bool(CODE_EXT.search(head)))


def check_bash(cmd):
    for seg in re.split(r"&&|\|\||[;|\n]", cmd):
        words = _words(seg)
        flags = [w for w in words if FLAG_RE.match(w)]
        if flags and _runs_repo_script(words):
            return reason("回そうとした命令: " + seg.strip(), flags[0])
    return ""


def _payload(ti):
    parts = [ti[k] for k in CONTENT_KEYS if isinstance(ti.get(k), str)]
    for e in ti.get("edits") or []:
        if isinstance(e, dict):
            parts += [e[k] for k in CONTENT_KEYS if isinstance(e.get(k), str)]
    return "\n".join(parts)


def reason(where, flag):
    return (
        "本番の前の書かない試し（旗 {}）なので止めました。\n"
        "  {}\n"
        "確かめは本番の実のデータで行い、間違いは本番で直します（核 §3・細目 §3「本番で確かめる」）。\n"
        "進め方:\n"
        "  ① 欠けた値は元の資料で確かめて本番へ書いてから、旗無しで本番を回す（元が無ければ止めて持ち主に聞く）\n"
        "  ② 結果は過去の実の結果と照らし、違えば本番で直してもう一度回す\n"
        "  ③ 社外へ送る前に人に見せたい時は、組んだ文面そのものを見せる（送る命令を試しで回さない）"
    ).format(flag, where)


def check(data, vals):
    """止めるなら理由、通すなら ""。"""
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
    return reason("書こうとした file: " + path, flag)
