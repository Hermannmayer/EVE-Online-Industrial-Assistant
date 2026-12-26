#!/usr/bin/env bash
# 测试分档脚本 — 开发循环用 fast/target，日常回归用 validate，提交前用 full
# 用法: scripts/run_tests.sh [fast|validate|target|full]（默认 validate）
# fast      纯计算/轻服务白名单（-m fast）
# validate  全部非 UI 业务测试（日常默认回归）
# target    只跑 git 变更相关测试文件；纯文档/配置变更直接跳过
# full      validate 的全量入口（保留旧调用方式）
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -x ".venv/Scripts/python.exe" ]]; then
  PY=".venv/Scripts/python.exe"
elif [[ -x ".venv/bin/python" ]]; then
  PY=".venv/bin/python"
else
  echo "找不到 .venv —— 先跑 \`uv sync --dev\`" >&2
  exit 2
fi

MODE="${1:-validate}"
JOBS="${EVE_TEST_JOBS:-auto}"
PARALLEL=()
if [[ "$JOBS" != "0" ]]; then
  PARALLEL=(-n "$JOBS")
fi

case "$MODE" in
  fast)
    "$PY" -m pytest tests/ -q -m fast --maxfail=1 "${PARALLEL[@]}"
    ;;
  validate|full)
    "$PY" -m pytest tests/ -q --maxfail=5 "${PARALLEL[@]}"
    ;;
  target)
    changed="$(git diff --name-only HEAD) $(git ls-files --others --exclude-standard)"
    files=()
    lib_changed=0
    for f in $changed; do
      if [[ -z "$f" ]]; then continue; fi
      if [[ "$f" == tests/*.py ]]; then
        if [[ -f "$f" ]]; then
          files+=("$f")
        fi
        continue
      fi
      [[ "$f" == *.py ]] || continue
      case "$f" in
        core/*|domain/*|services/*|api/*|bootstrap/*) lib_changed=1 ;;
      esac
      mod="${f%.py}"; mod="${mod//\//.}"
      name="${mod##*.}"; parent="${mod%.*}"
      pats=(-e "from $mod import" -e "import $mod")
      [[ "$parent" == "$mod" ]] || pats+=(-e "from $parent import $name")
      # shellcheck disable=SC2207
      files+=($(grep -rl "${pats[@]}" --include='*.py' tests/ 2>/dev/null || true))
    done
    if [[ ${#files[@]} -eq 0 ]]; then
      if [[ "$lib_changed" -eq 1 ]]; then
        echo "库代码有变更但未匹配到测试文件，跑 validate 全量" >&2
        "$PY" -m pytest tests/ -q --maxfail=5 "${PARALLEL[@]}"
      else
        echo "仅文档/配置/工具变更，无需跑测试" >&2
        exit 0
      fi
    else
      mapfile -t files < <(printf '%s\n' "${files[@]}" | sort -u)
      "$PY" -m pytest "${files[@]}" -q --maxfail=1
    fi
    ;;
  *)
    echo "用法: scripts/run_tests.sh [fast|validate|target|full]（默认 validate）" >&2
    exit 1
    ;;
esac
