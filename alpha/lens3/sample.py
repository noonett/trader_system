# -*- coding: utf-8 -*-
"""样本层 —— 全项目唯一的「可分析观测集」。

重构前，样本构建散在四处，过滤顺序各不相同：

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

from . import bs
from . import dwcore
from . import stats as st

CACHE_VER = "v8"          # 改口径时递增，自动失效旧缓存


# ---------------------------------------------------------------- 面板

def panel(h: int = 20, need_forward: bool = True,
          with_fin: bool = True, with_raw: bool = False,
          refresh: bool = False,
          require_full: bool | None = None) -> tuple:
    """建面板 —— 全项目唯一的面板入口。返回 (DataFrame, 日历字典)。

    为什么必须只有一个入口
    ---------------------
    重构前有四条路径，各自的列和过滤都不一样：

        dwcore.build_panel + prepare        原始层
            paper._full()                       生产/记录用，保留尾部但没有 ret
        sample.panel(h)                     研究用，有 ret 但剔掉尾部 h 天

    后果是真实的：「最新一天的候选」用 panel(h) 算会得到 h 天前的候选
    （实测 panel(h=20) 最后一天是 11-06，而数据到 12-04，
     差整整 20 个交易日），而 screen.py 又在走另一条。

    现在只留这一个函数，用开关表达差异：

        need_forward=True   研究用。要求前向收益完整，剔掉最后 h 天。
        need_forward=False  生产用。保留全部日期，ret 为 NaN。

        with_fin=True       加 PIT 财务（pb/pe/ep/roe_simple/慢变量）
        with_raw=True       加发行商原始字段（buy_n/sell_px/outstanding/high/low…）
                            —— 成本与容量分析需要它们

    面板只做「能不能分析」的过滤，不做任何策略选择：
        vwap > 0
        能反解 IV、能算 BS delta
        有标的日线（RV 可算）
        need_forward=True 时还要求前向收益完整
    其余条件（delta 上下限、价外幅度、gap 分位）由 RULES 施加。

    兼容：`require_full` 是 `need_forward` 的旧名，传了会覆盖。
    """
    if require_full is not None:
        need_forward = require_full

    tag = f"{CACHE_VER}_{'fwd' if need_forward else 'all'}" \
          f"{'_fin' if with_fin else ''}{'_raw' if with_raw else ''}"
    cache = os.path.join(dwcore.OUT, f"sample_{tag}_h{h}.pkl")
    # 数据指纹：源数据一变，这个面板就失效。
    # 只靠 CACHE_VER 是不够的 —— 当月 zip 每天追加，缓存会一直命中旧数据。
    # 先让数据层对齐（当月 zip / 日线 / UV），再算指纹。
    #
    # 顺序不能反。2026-12-11 就是这么漏的：这里先算 data_stamp()，
    # 而 data_stamp() 只是读文件大小、不触发任何刷新；本地 12.zip 还停在
    # 前一天，指纹与缓存一致，于是直接返回旧面板 —— build_panel() 里的
    # 「核对远端 + 刷日线」整段根本没被执行。
    # 结果：每日检查 0.4 分钟跑完，报的还是昨天的数据。
    #
    # build_panel() 在数据没变时是缓存命中（~2s），必须先调。
    dwcore.build_panel()
    stamp = dwcore.data_stamp()
    sf = cache + ".stamp"
    if os.path.exists(cache) and not refresh:
        try:
            old = open(sf, encoding="utf-8").read().strip()
        except OSError:
            old = ""
        if old == stamp:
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

    # 前向收益（唯一入口）。need_forward=True 时要求完整窗口，否则保留 NaN。
    d = d.sort_values(["code", "date"]).reset_index(drop=True)
    d["ret"] = dwcore.forward_return(d, h, require_full=need_forward)
    if need_forward:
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

    # 标的参考元数据：名称 + 波动率模型可预测性 R²
    # 放在面板里而不是让 screen 单独调一次，理由：
    #   ① 它们是 (underlying) 层面的静态表，和面板同源同生命周期
    #   ② 研究侧也需要 r2（此前一直在讨论「R² 低时 gap 还准不准」，
    #      但研究面板里没有这一列，导致这个检验没法做）
    d = dwcore.attach_meta(d)

    # 日期索引
    cal = {x: i for i, x in enumerate(sorted(d.date.unique()))}
    d["di"] = d.date.map(cal)

    keep = ["code", "date", "underlying", "name", "call", "strike", "S",
            "vwap", "volume", "turnover", "dte", "otm", "iv", "d_bs",
            "rv20", "rv60", "rv120", "vmin", "gap", "iv_skew", "skew_med",
            "ret", "di", "mom20", "mom60", "regime", "r2"]
    if with_fin:
        keep += [c for c in ("pb", "pe", "ep", "bps", "eps_ttm",
                             "roe", "roe_simple", "net_margin",
                             "gross_margin", "ocf_sales", "yoy")
                 if c in d.columns]
    if with_raw:
        # 成本与容量分析需要：发行商双边成交价/量、街货量、日内高低
        keep += [c for c in ("buy_n", "buy_px", "sell_n", "sell_px",
                             "outstanding", "issue_size", "high", "low",
                             "close", "ratio", "delta", "iv_hkex")
                 if c in d.columns]
    d = d[[c for c in keep if c in d.columns]].copy()
    d.to_pickle(cache)
    with open(sf, "w", encoding="utf-8") as f:
        f.write(stamp)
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
    """加波动率区制标签。

    2026-12-07：阈值改为**滚动 250 日分位**（只用当日及以前的历史）。
    旧口径用全样本分位，等于拿未来数据判过去区制——前视。
    实测 229 个交易日里 38 天标签不同，且 2026-12-01~12-04 由高波变中波。
    """
    try:
        from . import regime_monitor as rm
        sw = rm.vol_series(rm.warrant_universe(), "warrant")
        lo_s, hi_s = rm.thresholds(sw)
        d["regime"] = d.date.map(rm.stable_regime(sw, lo_s, hi_s))
    except Exception as e:                       # noqa: BLE001
        print(f"  [warn] 区制未接入: {type(e).__name__}")
        d["regime"] = np.nan
    return d


# ---------------------------------------------------------------- 期权面板

# 统一 schema —— 两种工具产出同一套列，规则与评估完全共用。
# 这是第一性原理重构的核心：不是「窝轮一套、期权一套」，
# 而是「一个合约表 + 一个规则表 + 一个评估器」。
COMMON = [
    "date", "underlying", "call", "strike", "expiry", "dte",
    "price",          # 入场价：窝轮 = VWAP，期权 = 结算价
    "iv",             # 自己反解或交易所给，都用百分数
    "d_bs",           # 自算 BS delta
    "otm",            # 价外为正
    "gap",            # min(RV) − IV
    "ret",            # 前向收益
    "rv20", "rv60", "rv120",
    "iv_skew",        # 该标的当日认沽 IV 中位 − 认购 IV 中位（|价外|≤10%）
    "regime",
    "instrument",     # "warrant" / "option"
]


def panel_option(h: int = 20, refresh: bool = False) -> tuple:
    """期权面板，输出与窝轮完全相同的 schema。

    与窝轮的关键差别：
        · 入场价用**结算价**（交易所每天给，即使没成交也有）
        · 出场价也用结算价，且**要求第 t+H 个交易日一定存在**
          （窝轮那边只能取「窗口内最后可观测 VWAP」，
           因为 52% 的权证在 20 天后没有成交）
        · IV 优先用交易所口径（已验证与自算相关 0.9554），缺失时自己反解
        · iv_skew 用同一套定义现算，所以三层规则可以完整地跑在期权上
    """
    cache = os.path.join(dwcore.OUT, f"optpanel_{CACHE_VER}_h{h}.pkl")
    if os.path.exists(cache) and not refresh:
        d = pd.read_pickle(cache)
        cal = {x: i for i, x in enumerate(sorted(d.date.unique()))}
        return d, cal

    from . import options as opt

    d = opt.load()
    if not len(d):
        raise SystemExit("没有期权数据：python -m alpha.lens3.options backfill")
    d["date"] = pd.to_datetime(
        "20" + d.date.astype(str).str[:2] + "-"
        + d.date.astype(str).str[2:4] + "-" + d.date.astype(str).str[4:])
    d["expiry"] = pd.to_datetime(d.expiry, format="%d%b%y", errors="coerce")
    d = d[d.expiry.notna() & d.und_close.notna() & (d.und_close > 0)].copy()
    d["dte"] = (d.expiry - d.date).dt.days
    d = d[(d.dte >= 5) & (d.dte <= 400) & (d.settle > 0)].copy()
    d["call"] = d.cp.str.upper().eq("C")
    d["stock_code"] = d.stock.astype(str).str.zfill(5)
    d["tau"] = d.dte / 365.0
    d["otm"] = np.where(d.call, (d.strike / d.und_close - 1) * 100,
                        (1 - d.strike / d.und_close) * 100)

    # IV：交易所口径优先（只对有成交的合约报），缺失时自己反解
    own = bs.implied_vol(d.settle.values, d.und_close.values,
                         d.strike.values, d.tau.values, d.call.values) * 100
    d["iv"] = np.where(d.iv > 0, d.iv, own)
    d = d[d.iv.notna() & (d.iv > 0) & (d.iv < 400)].copy()

    # delta：用最终采用的 IV 自算
    d["d_bs"] = bs.bs_delta(d.und_close.values, d.strike.values,
                            d.tau.values, d.iv.values / 100, d.call.values)

    # RV：复用 dwcore.underlying_vols（和窝轮同一份口径）
    uv = dwcore.underlying_vols()
    if len(uv):
        u = uv.rename(columns={"underlying": "stock_code"})
        u["stock_code"] = u.stock_code.astype(str).str.zfill(5)
        d = d.merge(u[["stock_code", "date", "rv20", "rv60", "rv120"]],
                    on=["stock_code", "date"], how="left")
    for c in ("rv20", "rv60", "rv120"):
        if c not in d.columns:
            d[c] = np.nan
    d["gap"] = d[["rv20", "rv60", "rv120"]].min(axis=1) - d.iv

    # 前向收益：第 t+H 个交易日的结算价（要求存在，不用「最后可观测价」）
    cal_list = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal_list)}
    d["di"] = d.date.map(pos)
    d["tdate"] = d.di.add(h).map({i: x for i, x in enumerate(cal_list)})
    fut = d[["stock_code", "expiry", "strike", "cp", "date", "settle"]].rename(
        columns={"date": "tdate", "settle": "settle_fwd"})
    d = d.merge(fut, on=["stock_code", "expiry", "strike", "cp", "tdate"],
                how="left")
    d = d[d.settle_fwd.notna() & (d.settle_fwd > 0)].copy()
    d["ret"] = d.settle_fwd / d.settle - 1

    # IV 偏斜：只取 |价外| ≤ 10% 的合约，认沽中位 − 认购中位（与窝轮同定义）
    near = d[d.otm.abs() <= 10]
    if len(near):
        sk = near.groupby(["stock_code", "date"]).apply(
            lambda g: g[~g.call].iv.median() - g[g.call].iv.median(),
            include_groups=False).rename("iv_skew").reset_index()
        d = d.merge(sk, on=["stock_code", "date"], how="left")
    else:
        d["iv_skew"] = np.nan

    d = _attach_regime(d)

    d["underlying"] = d.stock_code
    d["price"] = d.settle
    d["instrument"] = "option"
    keep = [c for c in COMMON if c in d.columns]
    d = d[keep].copy()
    d.to_pickle(cache)
    cal = {x: i for i, x in enumerate(sorted(d.date.unique()))}
    return d, cal


# ---------------------------------------------------------------- 规则

# 每个规则 = 一组布尔条件。全部只用当日可知信息。
RULES = {
    # v5 认沽三层：便宜 + 深价外 + 下跌保险没被抢
    #
    # 区制闸门（2026-12-07 加入）：高波期不做。
    # 依据是同一份面板按区制拆开后的结果 —— 高波期 R=1.18 [0.88, 1.52]、
    # 下界低于 1，逐笔平均 −19.9%、胜率 27.7%；中波 +60.0%/66.2%、
    # 低波 +69.2%/51.5%。且把高波期 × 持有期交叉后，H=5/10/20/30/40
    # 全部为负期望，说明这是区制问题不是持有期问题。
    #
    # 为什么闸门写进规则而不是写在 screen.py：
    # 它与 gap/delta/偏斜 一样，只用当日可知信息（RV20 由期货式历史算），
    # 所以属于「规则」而不是「展示层的提醒」。写在 screen 里就又是一条
    # 独立路径 —— 项目刚因为面板有四条路径统一过一次。
    "put_v5": dict(
        side=False, gap_top=0.20, abs_delta_max=0.30,
        skew_below_median=True, vwap_min=0.05, dte=(25, 250),
        otm_abs_max=40, exclude_regimes=("高波期",),
    ),
    # 认购两层（弱）：没有偏斜层
    # 同样加区制闸门：高波期不做是环境属性，不是认沽的特例。
    "call_v5": dict(
        side=True, gap_top=0.20, abs_delta_max=0.30,
        skew_below_median=False, vwap_min=0.05, dte=(25, 250),
        otm_abs_max=40, exclude_regimes=("高波期",),
    ),
    # 两层认沽（用于对照「偏斜层到底加了多少」）
    #
    # 与 put_v5 同口径（含高波期闸门）：逐层贡献必须在同一环境约束下比，
    # 否则最后一层的增量会把闸门效应一起算进去。价格/PB 等加层检验同理。
    "put_two": dict(
        side=False, gap_top=0.20, abs_delta_max=0.30,
        skew_below_median=False, vwap_min=0.05, dte=(25, 250),
        otm_abs_max=40, exclude_regimes=("高波期",),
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
    """按规则取样本。override 可以临时改任何一个条件。

    与工具无关：入场价列在窝轮里叫 `vwap`、在统一 schema 里叫 `price`，
    这里自动取可用的那个。这样同一套 RULES 能跑在两种工具上。
    """
    if rule not in RULES:
        raise KeyError(f"未知规则 {rule}；可选 {list(RULES)}")
    cfg = {**RULES[rule], **override}

    pcol = "price" if "price" in d.columns else "vwap"
    m = d.call.eq(cfg["side"])
    m &= d.d_bs.abs() <= cfg["abs_delta_max"]
    m &= d[pcol] >= cfg["vwap_min"]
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

    # 区制闸门：不做被排除的区制。
    # 用 ~isin 而不是 ==，这样将来加第二个区制只要改 RULES。
    excl = cfg.get("exclude_regimes")
    if excl:
        if "regime" not in d.columns:
            raise KeyError("规则要求 exclude_regimes，但面板没有 regime 列")
        m &= ~d.regime.isin(excl)

    return d[m].copy()


def gap_rank(d: pd.DataFrame) -> pd.Series:
    """当日该侧的 gap 百分位。规则与展示共用，避免两处各算一遍。"""
    return d.groupby(["date", "call"])["gap"].rank(pct=True)


# 展示用质量门槛：r2 是 HAR 波动率模型的样本外 R²，衡量「这个标的的波动
# 能不能被预测」，不是 IV 拟合质量。实测（2026，put_v5）：
#     r2 < 0.10 组  R=1.77 [0.75,3.30]  平均 +11.2%  29 注
#     r2 >= 0.10 组 R=4.65 [3.43,6.18]  平均 +71.2%  55 注
# 三个区制内都是高 r2 更好。但它是标的级静态属性，当门槛会砍掉一半标的，
# 且全部为样本内比较——所以**只用于展示排序，不进 RULES**。
R2_MIN = 0.10


def quality_order(d: pd.DataFrame) -> pd.DataFrame:
    """展示排序：先「波动可预测」（r2 >= R2_MIN），组内再按 gap 降序。

    为什么不是单纯按 gap：gap = RV − IV 天然偏好高波动标的，
    而高波动标的的 r2 往往更低。单纯按 gap 排会把「便宜但不可测」
    和「便宜且可测」混在一起——2026-12-07 之前就是这么排的。
    """
    if not len(d):
        return d
    if "r2" not in d.columns or d.r2.isna().all():
        return d.sort_values("gap", ascending=False)
    ok = (d.r2.fillna(-1) >= R2_MIN).astype(int)
    return (d.assign(_q=ok)
             .sort_values(["_q", "gap"], ascending=[False, False])
             .drop(columns="_q"))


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
        R=4.03, R_lo=3.24, p_be=19.9, mret=60.7, hit=61.5,
        n_obs=1530, n_firm=87, n_bet=87, blocks=8,
        kelly_quarter=13.0,
        caveat=("R 描述的是期权弹性不是 alpha；20 日必须平仓，否则深度价外会归零；"
                "数字含高波期闸门（高波期不交易）；区制阈值为滚动 250 日分位"),
    ),
    "put_two": dict(
        R=3.68, R_lo=3.23, p_be=21.4, mret=55.3, hit=59.3,
        n_obs=4138, n_firm=134, n_bet=134, blocks=8,
        caveat="去掉 IV 偏斜层后的两层规则，用于度量偏斜的增量",
    ),
    "call_v5": dict(
        R=1.14, R_lo=0.94, p_be=46.8, mret=-28.7, hit=21.4,
        n_obs=7530, n_firm=252, n_bet=252, blocks=8,
        caveat="R 的 95% 下界 0.94 < 1，平均收益 −28.7%、方向对 21.4%。不应使用。",
    ),
}

# 逐层贡献（规范面板，H=20，已包含高波期闸门，区制阈值为滚动 250 日分位）
# 高波期会稀释所有层的贡献：不剔高波时 gap 层只有 +0.57，
# 剔掉后是 +1.22 —— 因为高波期连最便宜的认沽也贵，gap 失去区分度。
LAYERS = [
    ("全部认沽（无 delta 限制）", 2.16, None),
    ("+ BS|delta|<=0.30", 2.46, 0.30),
    ("+ gap 前20%", 3.68, 1.22),
    ("+ IV偏斜<中位（=v5）", 4.03, 0.35),
]
