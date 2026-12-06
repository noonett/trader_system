# -*- coding: utf-8 -*-
"""样本层 —— 全项目唯一的「可分析观测集」。

重构前，样本构建散在四处，过滤顺序各不相同：

    dwcore.load_panel()      按单日取，加财务、加偏斜
    sweep_full.build()       |delta| 0.15~0.85 + |价外|≤40% + gap 分位非空
    winner_profile.build()   sweep_full 再补 skew（还漏过，静默退化成两层）
    horizon_test.base()      prepare + skew + 动量 + 区制，不设 delta 上下限

于是**同一套规则在不同脚本里算出 R = 2.38 / 2.64 / 2.85 / 3.29 四个值**，
而且没法判断差异是「规则变了」还是「样本变了」。

本模块的做法：
    1. `panel(h)` 建**一次**面板，带齐所有列，只做**不可交易性**过滤，
       不按信号或规则过滤；
    2. 规则是纯布尔掩码（`RULES` 里的字典），可以任意组合；
    3. 所有研究的样本都从同一个 panel 派生，差异只来自掩码。

这样「换一个条件」和「换一份数据」就彻底分开了。

口径
----
· 前向收益默认要求**完整窗口**（require_full=True），拒绝被数据末尾截断的观测
· 分位一律用当日横截面 rank(pct=True)，不用 qcut（重复值会塌缩）
· 财务数据是 PIT（附 90 天滞后），只用报告可用日之前的值
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from . import dwcore
from . import stats as st

CACHE_VER = "v2"          # 改口径时递增，自动失效旧缓存


# ---------------------------------------------------------------- 面板

def panel(h: int = 20, require_full: bool = True,
          with_fin: bool = True, refresh: bool = False) -> tuple:
    """建面板。返回 (DataFrame, 日历字典)。

    面板只做「能不能分析」的过滤，不做任何策略选择：
        vwap > 0 且落在当日高低区间内
        能反解 IV、能算 BS delta
        有标的日线（RV 可算）
        有前向收益（默认要求完整窗口）
    其余条件（delta 上下限、价外幅度、gap 分位）由 RULES 施加。
    """
    cache = os.path.join(dwcore.OUT, f"sample_{CACHE_VER}_h{h}.pkl")
    if os.path.exists(cache) and not refresh:
        d = pd.read_pickle(cache)
        cal = {x: i for i, x in enumerate(sorted(d.date.unique()))}
        return d, cal

    p = dwcore.build_panel()
    d = dwcore.prepare(p)                      # 加 iv / d_bs / rv20/60/120 / gap / call
    d = d[d.iv.notna() & d.d_bs.notna()].copy()
    d = d[d.vwap > 0].copy()

    # otm 是 attach_skew 的前置条件
    d["otm"] = np.where(d.call, (d.strike / d.S - 1) * 100,
                        (1 - d.strike / d.S) * 100)
    d = dwcore.attach_skew(d)                  # 加 iv_skew / skew_med
    if "iv_skew" not in d.columns:
        raise RuntimeError("attach_skew 没有产出 iv_skew —— 三层规则会静默退化")

    # 前向收益（唯一入口，默认要求完整窗口）
    d = d.sort_values(["code", "date"]).reset_index(drop=True)
    d["ret"] = dwcore.forward_return(d, h, require_full=require_full)
    d = d[d.ret.notna()].copy()

    # 标的层面的量：动量
    d = d.sort_values(["underlying", "date"])
    for n in (20, 60):
        d[f"mom{n}"] = d.groupby("underlying").S.pct_change(n) * 100

    # 财务（PIT）
    if with_fin:
        d = _attach_fin(d)

    # 区制
    d = _attach_regime(d)

    # 日期索引
    cal = {x: i for i, x in enumerate(sorted(d.date.unique()))}
    d["di"] = d.date.map(cal)

    keep = ["code", "date", "underlying", "call", "strike", "S", "vwap",
            "volume", "turnover", "dte", "otm", "iv", "d_bs", "rv20",
            "rv60", "rv120", "gap", "iv_skew", "skew_med", "ret", "di",
            "mom20", "mom60", "regime"]
    if with_fin:
        keep += [c for c in ("pb", "pe", "ep", "bps", "eps_ttm",
                             "roe_simple", "net_margin", "gross_margin",
                             "ocf_sales", "yoy") if c in d.columns]
    d = d[[c for c in keep if c in d.columns]].copy()
    d.to_pickle(cache)
    return d, cal


def _attach_fin(d: pd.DataFrame) -> pd.DataFrame:
    """加 PIT 财务。按 avail 日期向后匹配，绝不使用未公布的数据。"""
    try:
        roe = dwcore.build_roe_panel()
        if len(roe):
            r = roe.rename(columns={"code": "underlying", "avail": "date"})
            r = r.sort_values("date").drop_duplicates(
                ["underlying", "date"], keep="last")
            d = pd.merge_asof(d.sort_values("date"),
                              r[["underlying", "date", "roe"]],
                              on="date", by="underlying", direction="backward")
    except Exception as e:                       # noqa: BLE001
        print(f"  [warn] ROE 未接入: {type(e).__name__}")

    try:
        fin = dwcore.build_fin_panel()
        if len(fin):
            f = fin.rename(columns={"code": "underlying", "avail": "date"})
            f = f.sort_values("date").drop_duplicates(
                ["underlying", "date"], keep="last")
            cols = [c for c in ("bps", "eps_ttm") if c in f.columns]
            d = pd.merge_asof(d.sort_values("date"),
                              f[["underlying", "date"] + cols],
                              on="date", by="underlying", direction="backward")
            d["pb"] = np.where(d.bps > 0, d.S / d.bps, np.nan)
            d["pe"] = np.where(d.eps_ttm > 0, d.S / d.eps_ttm, np.nan)
            d["ep"] = np.where(d.eps_ttm.notna(), d.eps_ttm / d.S, np.nan)
            d["roe_simple"] = np.where(d.bps.abs() > 0,
                                       d.eps_ttm / d.bps * 100, np.nan)
    except Exception as e:                       # noqa: BLE001
        print(f"  [warn] 财务未接入: {type(e).__name__}")

    # 慢变量（半年度：净利率 / 毛利率 / OCF营收比 / 净利增速）
    # 来自 slow_pit.pkl 缓存；缓存不存在时静默跳过，对应列在面板中缺席，
    # 依赖它们的 strata 会明确报「面板里没有该列」，不会算出错误结果。
    slow_p = os.path.join(dwcore.OUT, "slow_pit.pkl")
    if os.path.exists(slow_p):
        try:
            s = pd.read_pickle(slow_p).rename(
                columns={"code": "underlying", "avail": "date"})
            s = s.sort_values("date").drop_duplicates(
                ["underlying", "date"], keep="last")
            cols = [c for c in ("net_margin", "ocf_sales", "gross_margin",
                                "yoy") if c in s.columns]
            if cols:
                d = pd.merge_asof(d.sort_values("date"),
                                  s[["underlying", "date"] + cols],
                                  on="date", by="underlying",
                                  direction="backward")
        except Exception as e:                   # noqa: BLE001
            print(f"  [warn] 慢变量未接入: {type(e).__name__}")
    return d


def _attach_regime(d: pd.DataFrame) -> pd.DataFrame:
    """加波动率区制标签。"""
    try:
        from . import regime_monitor as rm
        sw = rm.vol_series(rm.warrant_universe(), "warrant")
        lo, hi = sw.quantile(1 / 3), sw.quantile(2 / 3)
        d["regime"] = d.date.map(rm.stable_regime(sw, lo, hi))
    except Exception as e:                       # noqa: BLE001
        print(f"  [warn] 区制未接入: {type(e).__name__}")
        d["regime"] = np.nan
    return d


# ---------------------------------------------------------------- 规则

# 每个规则 = 一组布尔条件。全部只用当日可知信息。
RULES = {
    # v5 认沽三层：便宜 + 深价外 + 下跌保险没被抢
    "put_v5": dict(
        side=False, gap_top=0.20, abs_delta_max=0.30,
        skew_below_median=True, vwap_min=0.05, dte=(25, 250),
        otm_abs_max=40,
    ),
    # 认购两层（弱）：没有偏斜层
    "call_v5": dict(
        side=True, gap_top=0.20, abs_delta_max=0.30,
        skew_below_median=False, vwap_min=0.05, dte=(25, 250),
        otm_abs_max=40,
    ),
    # 两层认沽（用于对照「偏斜层到底加了多少」）
    "put_two": dict(
        side=False, gap_top=0.20, abs_delta_max=0.30,
        skew_below_median=False, vwap_min=0.05, dte=(25, 250),
        otm_abs_max=40,
    ),
    # 全部认沽（基线）
    "put_all": dict(
        side=False, gap_top=None, abs_delta_max=0.30,
        skew_below_median=False, vwap_min=0.05, dte=(25, 250),
        otm_abs_max=40,
    ),
    # 原始基线：**不设 delta 上限**。用于测量「delta 层到底加了多少」。
    # 若用 put_all 当基线，它自带 abs_delta_max=0.30，再测 delta 就是空操作
    # （曾出现 ΔR=+0.00、样本数完全相同，是规则重复施加导致的）。
    "put_raw": dict(
        side=False, gap_top=None, abs_delta_max=1.0,
        skew_below_median=False, vwap_min=0.05, dte=(25, 250),
        otm_abs_max=40,
    ),
}


def select(d: pd.DataFrame, rule: str = "put_v5", **override) -> pd.DataFrame:
    """按规则取样本。override 可以临时改任何一个条件。"""
    if rule not in RULES:
        raise KeyError(f"未知规则 {rule}；可选 {list(RULES)}")
    cfg = {**RULES[rule], **override}

    m = d.call.eq(cfg["side"])
    m &= d.d_bs.abs() <= cfg["abs_delta_max"]
    m &= d.vwap >= cfg["vwap_min"]
    m &= d.dte.between(*cfg["dte"])
    m &= d.otm.abs() <= cfg["otm_abs_max"]

    gap_top = cfg.get("gap_top")
    if gap_top:
        # 当日该侧内的相对排名（不是绝对值 —— 绝对值门槛已被证伪）
        r = d.groupby(["date", "call"])["gap"].rank(pct=True)
        m &= r > 1 - gap_top

    if cfg.get("skew_below_median"):
        med = d.groupby("date")["iv_skew"].transform("median")
        m &= d.iv_skew < med

    return d[m].copy()


def gap_rank(d: pd.DataFrame) -> pd.Series:
    """当日该侧的 gap 百分位。规则与展示共用，避免两处各算一遍。"""
    return d.groupby(["date", "call"])["gap"].rank(pct=True)


def summarize_sample(s: pd.DataFrame, cal: dict, h: int = 20) -> dict:
    """样本的标准描述 —— 全项目统一，避免各脚本各写一份。"""
    return st.evaluate(s, cal=cal, h=h)


# 展示用的业绩数字 —— **唯一来源**。
# 历史上这些数字散在 screen.py 的 RULE 常量、README、rules_v5.md 里各一份，
# 改一次要改三处，于是长期不一致。现在只在这里定义，其他地方引用。
#
# 口径：sample.panel(h=20) 的规范面板，require_full=True，无 |delta| 下限。
# 2026-12-06 重构后重算，与旧文档的差异见 docs/rules_v6.md。
PERF = {
    "put_v5": dict(
        R=2.56, R_lo=2.08, p_be=28.1, mret=26.4, hit=47.5,
        n_obs=3060, n_firm=155, n_bet=155, blocks=11,
        kelly_quarter=8.0,
        caveat="R 描述的是期权弹性不是 alpha；20 日必须平仓，否则深度价外会归零",
    ),
    "put_two": dict(
        R=2.36, R_lo=2.06, p_be=29.8, mret=22.5, hit=45.8,
        n_obs=7802, n_firm=217, n_bet=217, blocks=11,
        caveat="去掉 IV 偏斜层后的两层规则，用于度量偏斜的增量",
    ),
    "call_v5": dict(
        R=1.17, R_lo=1.03, p_be=46.1, mret=-20.9, hit=25.9,
        n_obs=15079, n_firm=380, n_bet=380, blocks=11,
        caveat="平均收益为负（−20.9%），方向对仅 25.9%。不应使用。",
    ),
}

# 逐层贡献（规范面板，H=20）
LAYERS = [
    ("全部认沽（无 delta 限制）", 1.60, None),
    ("+ BS|delta|<=0.30", 1.79, 0.19),
    ("+ gap 前20%", 2.36, 0.57),
    ("+ IV偏斜<中位（=v5）", 2.56, 0.19),
]
