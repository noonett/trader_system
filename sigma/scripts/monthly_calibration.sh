#!/usr/bin/env bash
# σ 后台 AI 月校准报告生成
#
# 对应 design_proposal_2026.md §三.2.2 + sigma/templates/ai-roles.md §四。
# 由 Makefile 的 `make monthly-calibration` 调用。
# 流程与 weekly_report.sh 同构，时间范围改为本月。

set -euo pipefail

# 往上找仓库根（2026-12 重构把 scripts/ 挪进 sigma/scripts/，
# 原来的 dirname/.. 变成 sigma/ 而不是仓库根，导致 traders/ 路径全错）
_find_repo_root() {
  _d="$(cd "$1" && pwd)"
  while [ "$_d" != "/" ] && [ -n "$_d" ]; do
    if [ -e "$_d/.git" ] || [ -e "$_d/AGENTS.md" ]; then printf '%s\n' "$_d"; return 0; fi
    _d="$(dirname "$_d")"
  done
  printf '%s\n' "$1"
}
WORKSPACE="$(_find_repo_root "$(dirname "$0")")"
TRADER="${SIGMA_TRADER:-default}"
TRADER_ROOT="$WORKSPACE/traders/$TRADER"
YEAR=$(date +%Y)
MONTH=$(date +%m)
OUTPUT_FILE="$TRADER_ROOT/reviews/monthly/${YEAR}-${MONTH}-auto.md"

echo "=== σ 后台月校准报告生成（trader: $TRADER）==="
echo "Month: ${YEAR}-${MONTH}"
echo "Output: ${OUTPUT_FILE}"
echo ""

MONTH_START="${YEAR}-${MONTH}-01"
GIT_LOG=$(cd "$WORKSPACE" && git log --oneline --since="$MONTH_START" --until="now" -- "traders/$TRADER/trades/" "traders/$TRADER/daily/" "traders/$TRADER/reviews/weekly/" 2>/dev/null || echo "(no commits this month)")

AI_ROLES="$WORKSPACE/sigma/templates/ai-roles.md"
PROMPT_TEMPLATE=""
if [ -f "$AI_ROLES" ]; then
    PROMPT_TEMPLATE=$(sed -n '/^## 四、后台月校准报告/,/^---$/p' "$AI_ROLES")
fi

FULL_PROMPT="$PROMPT_TEMPLATE

=== 本月 Git Log ===
$GIT_LOG
"

PROMPT_FILE="$TRADER_ROOT/reviews/monthly/${YEAR}-${MONTH}-prompt.txt"
mkdir -p "$(dirname "$PROMPT_FILE")"
echo "$FULL_PROMPT" > "$PROMPT_FILE"

echo "Prompt 已生成：$PROMPT_FILE"
echo "请复制到 Cursor AI / ChatGPT，将输出保存到：$OUTPUT_FILE"

if [ -f "$OUTPUT_FILE" ]; then
    cd "$WORKSPACE"
    git add "$OUTPUT_FILE"
    git commit -m "auto(monthly-calibration): ${YEAR}-${MONTH} AI 月校准报告 (trader: $TRADER)" || true
fi
