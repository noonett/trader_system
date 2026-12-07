# σ 系统后台批处理入口
# 对应 research/foundations/design_proposal_2026.md §三.2.2 / §三.2.3
# 多交易员支持：make weekly-report TRADER=alice

.PHONY: help day kpi clean clean-dry weekly-report monthly-calibration violations-scan notify notify-latest all \
        alpha-alpha alpha-daily alpha-verify alpha-coverage alpha-studies alpha-paper

TRADER ?= default
KIND   ?= auto
PY     ?= python

# 2026-12-06 重构：scripts/ 已并入 sigma/scripts/
SIGMA_SCRIPTS ?= sigma/scripts

help: ## 显示帮助
	@echo "σ 引擎（管住自己）："
	@echo "  make day                  — 生成今日盘前文件（含诚实上下文）"
	@echo "  make kpi                  — 查当前 KPI 退化级别"
	@echo "  make clean                — 合并后清理本地（不留债务）"
	@echo "  make clean-dry            — 只看会删什么，不动手"
	@echo "  make weekly-report        — AI 周读报告 prompt + 违规扫描"
	@echo "  make monthly-calibration  — AI 月校准报告 prompt + KPI alert"
	@echo "  make violations-scan      — 单独跑违规扫描"
	@echo "  make notify MSG=\"...\"     — 推一条文本到企业微信群"
	@echo "  make notify-latest        — 推最新一期告警/周报/月报到群"
	@echo ""
	@echo "α 引擎（看懂市场）："
	@echo "  make alpha-daily          — 港股权证每日候选"
	@echo "  make alpha-verify         — 逐层贡献与稳健性"
	@echo "  make alpha-coverage       — 重跑覆盖率漏斗"
	@echo ""
	@echo "多交易员：make weekly-report TRADER=alice"
	@echo "默认交易员：$(TRADER)"

# ---------------------------------------------------------------- σ 引擎

# ---------------------------------------------------------------- 仓库卫生
# 纪律：每次合入 master 后跑一次 make clean，不留债务
clean: ## 合并后清理本地（删未引用缓存 / pycache / node_modules，跑管线验证）
	@$(PY) tools/repo_clean.py

clean-dry: ## 只看会删什么，不动手
	@$(PY) tools/repo_clean.py --dry-run

# ---------------------------------------------------------------- σ 日常
day: ## 生成今日盘前文件（含诚实上下文：上次交易、KPI 级别、未确认 alert）
	@$(PY) $(SIGMA_SCRIPTS)/new_day.py --trader $(TRADER)

kpi: ## 查当前 KPI 退化级别
	@$(PY) $(SIGMA_SCRIPTS)/kpi_alert.py --trader $(TRADER)
weekly-report: violations-scan ## 周末：AI 周读报告 + 违规扫描
	@SIGMA_TRADER=$(TRADER) bash $(SIGMA_SCRIPTS)/weekly_report.sh

monthly-calibration: violations-scan ## 月末：AI 月校准报告 + KPI alert
	@SIGMA_TRADER=$(TRADER) bash $(SIGMA_SCRIPTS)/monthly_calibration.sh
	@$(PY) $(SIGMA_SCRIPTS)/kpi_alert.py --trader $(TRADER)

violations-scan: ## 跑 5 类违规检测
	@$(PY) $(SIGMA_SCRIPTS)/violations_scan.py --trader $(TRADER)

notify: ## 推一条文本到企业微信群（make notify MSG="..."）
	@$(PY) $(SIGMA_SCRIPTS)/notify_wecom.py --text "$(MSG)"

notify-latest: ## 推最新一期报告（make notify-latest [KIND=alert|weekly|monthly]）
	@$(PY) $(SIGMA_SCRIPTS)/notify_wecom.py --latest $(KIND) --trader $(TRADER)

all: weekly-report ## 全部跑一遍（等同 weekly-report）

# ---------------------------------------------------------------- α 引擎
# 2026-12-06 重构：research/valuation/lens3 → alpha/lens3
# 旧的 lens-* 系列目标（lens / lens-resume / lens-report / lens-doc /
# lens-market / lens-deep / lens-event / lens-all / lens-publish）已删除：
# 它们指向 research/valuation/lens/ 下十几个脚本，那个目录和那些脚本都不存在了。

alpha-daily: ## 港股权证每日候选（三层规则）
	@$(PY) -m alpha.lens3.screen --daily

alpha-verify: ## 逐层贡献 + 硬编码数字校验（不一致即失败）
	@$(PY) -m alpha.lens3.studies layers
	@$(PY) -m alpha.lens3.studies perf

alpha-coverage: ## 重跑覆盖率漏斗（原始行 → 扫描样本）
	@$(PY) -m alpha.lens3.coverage

alpha-studies: ## 全部研究（逐层/周期/区制/加层/画像）
	@$(PY) -m alpha.lens3.studies layers
	@$(PY) -m alpha.lens3.studies regime
	@$(PY) -m alpha.lens3.studies augment

alpha-paper: ## 纸面跟踪：健康检查 + 记录 + 结算 + 报告
	@$(PY) -m alpha.lens3.paper all

alpha-alpha: alpha-daily ## alpha-daily 的别名
