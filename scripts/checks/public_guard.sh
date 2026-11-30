#!/usr/bin/env bash
# 公開の検査の手元の口。渡す値は ci.yml の job public-guard の呼び口の with: から読み手で読む（写さない）。
# CI では照らさない（job public-guard が secret の顧客の語と PR の event で照らす）。
# 手元は CI と同じ判定にする: 手元に無い 2 つ（顧客の語の secret・PR の event）だけを CI の job へ渡したと名指し、
# 残り（中身・歴史・commit の説明と名義）は guard.py の同じ本体で照らす。当たりは赤・それ以外の照らしていない物も赤。
#   - PR の題・本文: 手元には PR が無い。今の枝の push の event を渡し、範囲（出所の今の main..HEAD）は guard.py が決める。
#   - 顧客の語: 環境に無い時だけ、どこにも無い使い捨ての 1 語を渡す（照合の道を通す。語の照合そのものは CI の job が持つ）。
set -euo pipefail
cd "$(dirname "$0")/../.."
[ "${GITHUB_ACTIONS:-}" = "true" ] && exit 0
out="$(python3 public-guard/workflow_reader.py guard-args .github/workflows/ci.yml)"
args=()
while IFS= read -r line; do [ -n "$line" ] && args+=("$line"); done <<< "$out"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
handed=("PR の題・本文（手元に PR が無い。出す前の守りの hook pr_text と CI の job public-guard が照らす）")
if [ -z "${GITHUB_EVENT_PATH:-}" ]; then
  branch="$(git symbolic-ref -q --short HEAD || true)"
  python3 - "$work/event.json" "$(git rev-parse HEAD)" "$branch" <<'PY'
import json, sys
path, head, branch = sys.argv[1:]
json.dump({"before": "0" * 40, "after": head, "ref": f"refs/heads/{branch}" if branch else "",
           "repository": {"default_branch": "main"}}, open(path, "w", encoding="utf-8"))
PY
  export GITHUB_EVENT_PATH="$work/event.json"
else
  handed=()
fi
if [ -z "${AF_DENY_WORDS:-}${AF_DENY_WORDS_FILE:-}" ] && [ -z "$(printf %s "${AF_DENY_BUNDLE:-}" | tr -d '[:space:]')" ]; then
  AF_DENY_WORDS="af-local-$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
  export AF_DENY_WORDS
  handed+=("顧客の語（secret AF_DENY_BUNDLE・AF_DENY_WORDS は CI の job public-guard にだけ在る）")
fi
code=0
python3 public-guard/guard.py "${args[@]}" || code=$?
if [ "$code" -eq 0 ] && [ ${#handed[@]} -gt 0 ]; then
  echo "手元の判定は CI と同じ（緑）。手元に無く CI の job public-guard へ渡した物:"
  printf '  %s\n' "${handed[@]}"
fi
exit "$code"
