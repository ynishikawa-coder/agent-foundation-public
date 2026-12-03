#!/usr/bin/env python3
"""PR 本文を、土台の PR の型（.github/pull_request_template.md）と差分に照らす道具。

意図: PR 本文の欄の抜けと、本文に書いた「触る path」と差分のずれを、レビューの窓の目でなく機械で先に見つける。
使う側の repo ごとに同じ照らしを写して持たない（PR の型の正本は土台の 1 つ・repo だけの値は値の表）。
課題: 使う側の repo が PR の型の見出しを写した照らしを自前で持ち、型が変わると写しが古い見出しで照らした。
タスクの置き場の URL の形のような repo だけの値も、道具の中に書き込まれていた。
原因: 土台に PR 本文を照らす道具が無く、照らしたい repo が型と値ごと自前で作るしか無かった。

  python3 plugins/checker/scripts/pr_body.py lines [<base> [<head>]]
      … <base>（既定 origin/main）...<head>（既定 HEAD）の差分から「触る path:」の 1 行を起こす（本文に貼る時だけ）
  python3 plugins/checker/scripts/pr_body.py check [--ci] --body-file <file> [--template <file>] [<base> [<head>]]
      … 本文の file を手元の差分（git diff --name-only <base>...<head>）と照らす
  python3 plugins/checker/scripts/pr_body.py check [--ci] --repo <owner/name> --pr <番号> [--template <file>]
      … GitHub の PR の本文と変えた file の並び（pulls/<番号>/files）を REST で読んで照らす（GITHUB_TOKEN が在れば付ける）

照らす事:
  ①PR の型の今の `## ` の見出しが本文に全部在る（型に無い見出しは照らさない。土台を直す PR だけの「使う側の写しの残り」は除く）。
  ②「触る path:」の行は既定で書かなくてよい（触った path はレビューの窓が差分から取る＝CONTRIBUTING.md §1）。書いた時は
    1 行だけで、並べた path が差分の file と過不足なく合う。値の表の pr_body_touched_required が true の repo では必ず書く。
  ③値の表の pr_body_task_url（正規表現の並び）が在れば、型の最初の見出しの節にどれか 1 行が当たる（タスクの URL が在る）。
  `<!-- -->` の注は照らす前に外す。
値の表: 使う側の repo の根の config/skill-values.json の checker.review-pr（鍵と型の正本は lib/schema.json）。表が壊れていれば
  照らせない（既定で通さない）。
PR の型: --template を省くと、入った checker と同じ版の土台の物（lib/af_place.py の foundation_file）を読む。
終わり方: 0＝合う／1＝合わない（合わない所を 1 行ずつ・最後に `#合わない <数>`）／2＝照らせない（使い方の誤り・本文や型や差分や
  値の表を読めない。訳は標準エラー）。
--ci（check だけ）: 合わない所も照らせない訳も GitHub の警告（::warning）と job の要約（GITHUB_STEP_SUMMARY の file）に出し、
  いつも 0 で終わる（知らせるだけで job を止めない）。要約に書けない時はその訳も警告に出す。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

sys.dont_write_bytecode = True
CHECKER_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(CHECKER_ROOT, "lib"))
import af_place as P  # noqa: E402  土台の在り処探しの 1 本の口（土台の skill-values/ への symlink）
import skill_values as SV  # noqa: E402  値の表の 1 本の口（同じ symlink）

API = "https://api.github.com"
TEMPLATE = ".github/pull_request_template.md"
FOUNDATION_ONLY = "使う側の写しの残り"   # 土台を直す PR だけの欄（型に機械で読める印が無い）
TOUCHED = "触る path:"
COMMENT = re.compile(r"<!--.*?-->", re.S)
NOT_MATCH = "PR 本文が型と差分に合わない"
CANNOT = "PR 本文を照らせない（pr_body の終わり方 2）"


class Cannot(Exception):
    """照らせない（終わり方 2）。"""


def _git(*args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(["git", *args], capture_output=True, env=env)


def diff_paths(base, head="HEAD"):
    r = _git("diff", "--name-only", "-z", f"{base}...{head}")
    if r.returncode != 0:
        raise Cannot(f"差分を読めない（git diff {base}...{head}）")
    try:
        return sorted(p for p in r.stdout.decode("utf-8").split("\0") if p)
    except UnicodeDecodeError:
        raise Cannot(f"差分の file の名が UTF-8 でない（git diff {base}...{head}）") from None


def touched_line(paths):
    return TOUCHED + " " + "・".join(f"`{p}`" for p in paths)


def headings(template_text):
    hs = [ln[3:].strip() for ln in COMMENT.sub("", template_text).splitlines() if ln.startswith("## ")]
    return [h for h in hs if h != FOUNDATION_ONLY]


def sections(body):
    """本文 → {見出し: 中身}（`## ` の段だけ。`### ` は中身に含む）。"""
    out, cur = {}, None
    for ln in body.splitlines():
        if ln.startswith("## "):
            cur = ln[3:].strip()
            out[cur] = []
        elif cur is not None:
            out[cur].append(ln)
    return {k: "\n".join(v) for k, v in out.items()}


def _listed(text):
    toks = re.findall(r"`([^`]+)`", text)
    return set(toks or (t for t in re.split(r"[\s、，,・]+", text) if t))


def check(body, template_text, paths, values=None):
    """合わない所の並び（空なら合う）。values は値の表の checker.review-pr。"""
    values = values or {}
    hs = headings(template_text)
    if not hs:
        raise Cannot("PR の型に `## ` の見出しが無い")
    body = COMMENT.sub("", body)
    secs = sections(body)
    out = [f"欄が無い: ## {h}" for h in hs if h not in secs]
    rows = SV.patterns_of("checker", "review-pr", "pr_body_task_url", values)
    if rows and SV.hit(rows, secs.get(hs[0], "")) is None:
        out.append(f"「{hs[0]}」にタスクの URL が無い（値の表 checker.review-pr.pr_body_task_url のどれにも当たらない）")
    lines = [ln.strip() for ln in body.splitlines() if ln.strip().startswith(TOUCHED)]
    if len(lines) > 1 or (not lines and values.get("pr_body_touched_required") is True):
        out.append(f"「{TOUCHED}」の行が 1 つでない（{len(lines)} 行）")
    elif lines:
        wrote = _listed(lines[0][len(TOUCHED):])
        out += [f"差分に在るのに触る path に無い: {p}" for p in sorted(set(paths) - wrote)]
        out += [f"触る path に在るのに差分に無い: {p}" for p in sorted(wrote - set(paths))]
    return out


def _read(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        raise Cannot(f"{what}を読めない（無い・UTF-8 でない）: {path}") from None


def template_text(explicit):
    path = explicit or P.foundation_file(TEMPLATE, CHECKER_ROOT)
    if not path:
        raise Cannot(f"土台の PR の型 {TEMPLATE} が見つからない: {P.miss_note()}")
    return _read(path, "PR の型")


def table_values():
    top = _git("rev-parse", "--show-toplevel")
    starts = [top.stdout.decode().strip()] if top.returncode == 0 else []
    try:
        return SV.section("checker", "review-pr", strict=True, starts=starts)
    except SV.ValuesError as e:
        raise Cannot(f"値の表を読めない: {e}") from None


def _get(url):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        req.add_header("Authorization", "Bearer " + tok)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise Cannot(f"GitHub を読めない（{url}）: {e}") from None


def pr_material(repo, num):
    """(本文, 変えた file の並び)。並びは pulls/<番号>/files を頁ごとに読む（改名は新しい名と古い名の両方）。"""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not str(num).isdigit():
        raise Cannot(f"--repo は owner/name・--pr は番号: {repo} {num}")
    pr = _get(f"{API}/repos/{repo}/pulls/{num}")
    paths, page = set(), 1
    while True:
        got = _get(f"{API}/repos/{repo}/pulls/{num}/files?per_page=100&page={page}")
        if not isinstance(got, list):
            raise Cannot("pulls/files の返しが並びでない")
        for f in got:
            paths.update(p for p in (f.get("filename"), f.get("previous_filename")) if p)
        if len(got) < 100:
            break
        page += 1
    return str(pr.get("body") or ""), sorted(paths)


def _esc(s):
    """GitHub の警告の文の字を包む（改行や % で命令が切れない・増えない）。"""
    return s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def ci_out(title, lines):
    for ln in lines:
        print(f"::warning title={title}::{_esc(ln)}", flush=True)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"### {title}\n" + "".join(f"- {ln}\n" for ln in lines))
        except OSError:
            raise Cannot(f"job の要約に書けない: {path}") from None


USAGE = ("使い方: pr_body.py lines [<base> [<head>]] ／ pr_body.py check [--ci] (--body-file <file> [<base> [<head>]] | "
         "--repo <owner/name> --pr <番号>) [--template <file>]")


def run(argv):
    """lines は出して None、check は合わない所の並び。照らせない時は Cannot。"""
    if not argv or argv[0] not in ("lines", "check"):
        raise Cannot(USAGE)
    cmd, rest = argv[0], list(argv[1:])
    if cmd == "lines":
        if len(rest) > 2 or any(a.startswith("-") for a in rest):
            raise Cannot(USAGE)
        print(touched_line(diff_paths(*(rest or ["origin/main"]))))
        return None
    opt = {}
    while rest and rest[0] in ("--body-file", "--template", "--repo", "--pr"):
        if len(rest) < 2:
            raise Cannot(f"{rest[0]} に値が無い")
        opt[rest[0]] = rest[1]
        rest = rest[2:]
    remote = "--repo" in opt or "--pr" in opt
    if any(a.startswith("-") for a in rest) or len(rest) > 2 or (remote and (rest or "--body-file" in opt
                                                                             or not {"--repo", "--pr"} <= opt.keys())) \
            or (not remote and "--body-file" not in opt):
        raise Cannot(USAGE)
    tmpl = template_text(opt.get("--template"))
    values = table_values()
    if remote:
        body, paths = pr_material(opt["--repo"], opt["--pr"])
    else:
        body, paths = _read(opt["--body-file"], "本文"), diff_paths(*(rest or ["origin/main"]))
    return check(body, tmpl, paths, values)


def main(argv):
    ci = argv[:1] == ["check"] and "--ci" in argv[1:]
    if ci:
        argv = [a for a in argv if a != "--ci"]
    try:
        out = run(argv)
        if ci and out:
            ci_out(NOT_MATCH, out)
    except Cannot as e:
        if not ci:
            sys.stderr.write("pr_body: " + str(e) + "\n")
            return 2
        try:
            ci_out(CANNOT, [str(e)])
        except Cannot as e2:
            print(f"::warning title={CANNOT}::{_esc(str(e2))}")
        print("#照らせない")
        return 0
    if out is None:
        return 0
    if not ci:
        for ln in out:
            print(ln)
    print(f"#合わない {len(out)}")
    return 0 if ci or not out else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
