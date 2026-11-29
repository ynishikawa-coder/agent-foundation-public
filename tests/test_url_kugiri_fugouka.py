"""GitHub の REST の URL に入れる外から来た文字列（枝の名・file の path・番号）を、path の 1 区切りとして 1 回だけ符号化する約束。

意図: base の枝の名が日本語・`/`・`#` を含む PR でも、レビューの関所（plugins/checker/scripts/review_gate.py）と
公開の repo の見回り（public-guard/patrol.py）が止まらず GitHub の記録を読んで判定する。
課題: base の枝の名が日本語の PR で、関所が 'ascii' codec の誤りで止まり、判定に入れなかった。
原因: 2 つの道具とも URL の path を `%`・f 文字列で直に組み、枝の名や file の path を符号化せずに埋めていた
（組む口が呼ぶ所ごとに散り、どこで符号化するかの決まりが無かった）。組む口を 1 つ（review_gate の _api・patrol の api）にし、
そこで区切りごとに 1 回だけ符号化する形にした。
ここでは日本語と `/`・`#`・`?`・`%` を含む作り物の枝の名をわざと入れ、urlopen に渡る URL が ASCII で、区切りを 1 回戻すと
元の名に戻る（符号化の抜けも二重の符号化も無い）かを、網を使わず確かめる。
"""
import importlib.util
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("review_gate_url", ROOT / "plugins" / "checker" / "scripts" / "review_gate.py")
rg = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(rg)
sys.path.insert(0, str(ROOT / "public-guard"))
import patrol  # noqa: E402

BRANCH = "claude/20261129-版上げの直し"
ODD = "claude/直し#1?a=b&c%20d"   # 区切り・問い・符号の字を含む作り物の枝の名
HEAD = "0123456789abcdef0123456789abcdef01234567"


def _区切り(url, before):
    """url の中で before の直後に来る 1 区切り（/ か ? か末尾まで）を返す。"""
    rest = url.split(before, 1)[1]
    for end in "/?":
        rest = rest.split(end, 1)[0]
    return rest


class _Res:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.body.encode("utf-8")


def _urlopen_rec(seen, base):
    """本物の _get を通し、urlopen に渡る URL を記録する（網は使わない）。"""
    def urlopen(req, timeout=None):
        url = req.full_url
        url.encode("ascii")   # 符号化の抜けがあればここで止まる（元の誤りと同じ所）
        seen.append(url)
        if "/rules/branches/" in url:
            return _Res('[{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "check"}]}}]')
        if "/pulls/" in url:
            return _Res('{"state": "open", "merged": false, "mergeable_state": "clean", "head": {"sha": "%s"}, '
                        '"base": {"ref": "%s"}}' % (HEAD, base.replace("\\", "\\\\").replace('"', '\\"')))
        if "/check-runs" in url:
            return _Res('{"check_runs": []}')
        if "/actions/runs" in url:
            return _Res('{"workflow_runs": []}')
        return _Res("[]")
    return urlopen


def test_関所は日本語の枝の名を_1_回だけ符号化して必須の検査を読む(monkeypatch):
    for base in (BRANCH, ODD):
        seen = []
        monkeypatch.setattr(rg.urllib.request, "urlopen", _urlopen_rec(seen, base))
        pr, required, states, comments = rg.read_facts("o/r", 7, "", wait=lambda s: None)
        assert required == ["check"]
        rules = [u for u in seen if "/rules/branches/" in u]
        assert rules, seen
        seg = _区切り(rules[0], "/rules/branches/")
        assert urllib.parse.unquote(seg) == base   # 1 回戻すと元の名（抜けも二重も無い）
        assert "/" not in seg and "#" not in seg and "?" not in seg


def test_関所の_api_は区切りごとに符号化し_ASCII_の名はそのまま():
    assert rg._api("o/r", "/rules/branches/%s", BRANCH) == \
        "/repos/o/r/rules/branches/" + urllib.parse.quote(BRANCH, safe="")
    assert rg._api("o/r", "/pulls/%s", 12) == "/repos/o/r/pulls/12"
    assert rg._api("o/r") == "/repos/o/r"
    assert rg._api("o/r", "/actions/runs?head_sha=%s", HEAD) == "/repos/o/r/actions/runs?head_sha=" + HEAD


class _Rec(patrol.GitHub):
    def __init__(self, branch, wf_path):
        super().__init__(None)
        self.branch, self.wf_path, self.seen = branch, wf_path, []

    def req(self, path, method="GET", body=None):
        path.encode("ascii")
        self.seen.append(path)
        if "/contents/.github/workflows?" in path:
            return 200, [{"type": "file", "name": "検査.yml", "path": self.wf_path}]
        if path.startswith("/repos/o/x/pulls?"):
            return 200, []
        if path == "/repos/o/x":
            return 200, {"default_branch": self.branch}
        return 200, ([] if "/rules/branches/" in path else {})


def test_見回りは日本語の既定の枝と_file_の_path_を符号化して読む():
    wf_path = ".github/workflows/検査.yml"
    for branch in (BRANCH, ODD):
        gh = _Rec(branch, wf_path)
        patrol.inspect(gh, {"full_name": "o/x", "default_branch": branch})
        patrol.fixing_prs(gh, "o/x")
        for before in ("/branches/", "/rules/branches/"):
            got = [u for u in gh.seen if before in u and (before != "/branches/" or "/rules/" not in u)]
            assert got and urllib.parse.unquote(_区切り(got[0], before)) == branch, gh.seen
        refs = [urllib.parse.parse_qs(urllib.parse.urlsplit(u).query)["ref"][0] for u in gh.seen if "ref=" in u]
        assert refs and all(r == branch for r in refs), gh.seen
        files = [u for u in gh.seen if "/contents/.github/workflows/" in u]
        assert files and urllib.parse.unquote(urllib.parse.urlsplit(files[0]).path) == "/repos/o/x/contents/" + wf_path
