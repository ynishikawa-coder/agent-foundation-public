"""PostToolUse — 本番の前の「書かない試し」を回した手と、その旗を道具に足した手を、隣に名指しで知らせる。

意図: 確かめは本番の実のデータで行い、間違いは本番で直す（核 §3・細目 §3「本番で確かめる」）。
課題: 書かない試しの旗で回し、仮の値や作り物のデータで通した結果を「確かめた」と報告し、本番の誤りが残った。
原因: 試しの旗（--dry-run など）を持つ道具と、それを回す手順が土台と各 repo に在り、試しが確かめの代わりに使えた。

形の定義は 1 つ: 古い形の一覧（plugins/core/古い形.json）の行 trial-flag と、その照らし方（kaku.py の old_view）。
この見張りは入った土台と同じ版の行をそのまま読む（旗・命令・旗の定義の形をここに写さない）。だから見張りが知らせる
形は、起動の時に行が使う側で名指す形の中に必ず在る。
1 段目（CONTRIBUTING §8）: 使う側に試しの旗の道具と手順が残る間は止めず知らせる。使う側から消えたのを kaku.py olds で
確かめたら、2 段目でこの見張りを pre（止める）へ替える。
知らせる: ① Bash の命令（.sh の中身として読む）に行が当たった時。ただし当たりの頭が引用符の中・heredoc の本文に在る物は
  知らせない（commit の文や渡す字に旗の名を書くのは回す手でない）＝行より狭くだけ倒す
  ② 行の files に入る file へ書いた中身（Write・Edit の新しい字）に行が当たった時
射程の外（正直に書く）: 仮の値で回す・作り物のデータで端から端まで通すは形で見分けられない＝核と細目 §3 の決まりで持つ。
行と照らし方が見つからない時は見張りの壊れとして名指す（黙って通さない）。
"""
from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path

import guard_common as G

ROW_ID = "trial-flag"
KAKU_REL = os.path.join("plugins", "core", "scripts", "kaku.py")
OLDS_REL = os.path.join("plugins", "core", "古い形.json")
COMMAND_AS = "命令.sh"           # Bash の命令は .sh の中身として行に当てる
WRITE_TOOLS = {"Write", "Edit", "MultiEdit"}
CONTENT_KEYS = ("content", "new_string")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([\w-]+)\1")
FLAG_WORD = re.compile(r"--[^\s\"'`=)|,]*(?:dry|write|rehearsal|試し|書かない)[^\s\"'`=)|,]*", re.I)

# この見張りが回る出来事と関数（guard.py がこの宣言を読んで回す＝入口の一覧に足さない）
HOOKS = {"post": "notice"}

_LOADED = None


def row():
    """(照らし方の kaku, 行 trial-flag)。入った guard と同じ版の土台から読む。読めなければ例外（見張りの壊れ）。"""
    global _LOADED
    if _LOADED is None:
        kaku_path = G.foundation_file(KAKU_REL)
        olds_path = G.foundation_file(OLDS_REL)
        if not kaku_path or not olds_path:
            raise RuntimeError("古い形の行 trial-flag と照らし方（plugins/core）が見つからない" + G.miss_note())
        kaku = G.load_module("af_core_kaku_for_rehearsal", kaku_path)
        rows = [r for r in kaku.olds_table(Path(olds_path)) if r["id"] == ROW_ID]
        if not rows:
            raise RuntimeError(f"古い形の一覧に行 {ROW_ID} が無い")
        _LOADED = (kaku, rows[0])
    return _LOADED


def _masked(text):
    """引用符の中と heredoc の本文の字の位置（そこが頭の当たりは回す手でない）。"""
    out, q, end, i = set(), "", None, 0
    lines = text.split("\n")
    pos = 0
    for line in lines:
        if end is not None:
            out.update(range(pos, pos + len(line) + 1))
            if line.strip() == end:
                end = None
            pos += len(line) + 1
            continue
        i = 0
        while i < len(line):
            c = line[i]
            if c == "\\" and q != "'" and i + 1 < len(line):
                if q:
                    out.update((pos + i, pos + i + 1))
                i += 2
                continue
            if q:
                out.add(pos + i)
                if c == q:
                    q = ""
            elif c in "'\"":
                q = c
                out.add(pos + i)
            i += 1
        if q:
            out.add(pos + len(line))
        m = HEREDOC.search(line)
        if m and not q:
            end = m.group(2)
        pos += len(line) + 1
    return out


def check_bash(cmd):
    kaku, r = row()
    view = kaku.old_view(r, COMMAND_AS, cmd)
    masked = _masked(view)
    pos = 0
    while True:
        m = r["re"].search(view, pos)
        if not m:
            return ""
        if m.start() not in masked:
            return reason("回した命令: " + m.group(0).strip(), _flag(m.group(0)))
        pos = m.start() + 1


def _in_files(r, path):
    """file が行の files（git の pathspec の * と :(exclude)）に入るか。外す方は広めに当てる（見張りを行より広げない）。"""
    rel = path
    if os.path.isabs(path):
        rel = os.path.relpath(path, G._repo_root(os.path.dirname(path)))
    rel = rel.replace(os.sep, "/")
    inc = [p for p in r["files"] if not p.startswith(":(exclude)")]
    exc = [p[len(":(exclude)"):] for p in r["files"] if p.startswith(":(exclude)")]
    if not any(fnmatch.fnmatchcase(rel, p) for p in inc):
        return False
    return not any(fnmatch.fnmatchcase(rel, p) or fnmatch.fnmatchcase("x/" + rel, p) for p in exc)


def _payload(ti):
    parts = [ti[k] for k in CONTENT_KEYS if isinstance(ti.get(k), str)]
    for e in ti.get("edits") or []:
        if isinstance(e, dict):
            parts += [e[k] for k in CONTENT_KEYS if isinstance(e.get(k), str)]
    return "\n".join(parts)


def check_write(path, content):
    kaku, r = row()
    if not path or not content or not _in_files(r, path):
        return ""
    m = r["re"].search(kaku.old_view(r, path, content))
    return reason("書いた file: " + path, _flag(m.group(0))) if m else ""


def _flag(text):
    words = FLAG_WORD.findall(text)
    return words[-1] if words else text.strip()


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
    return check_write(str(ti.get("file_path") or ""), _payload(ti))
