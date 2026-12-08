# -*- coding: utf-8 -*-
"""区制监控 v2：在信号实际作用的池子上量周期。

第一性原理修正（v1 的两个错误）：

    ① 股票池错了
       v1 用 kline_cache 里全部 2,221 只股票算全市场 RV20 中位，得 52.6%。
       但信号只作用于「有权证发行」的标的，在那个池子里是 45.8%。
       两者相差 6.8pp，一个判高波期、一个判中波期，结论相反。
       区制必须与信号作用的对象同池，否则量的是另一个市场。

    ② 分类噪声太大
       v1 按当日值直接对比阈值，2026-05 出现连续四次翻转
       （高→中→高→中，5/7、5/11、5/13、5/14）。
       原因是阈值只差 4.4pp，日度波动就能穿越。
       修正：用 5 日均值判定，并且要求连续 3 日同侧才算切换。

区制定义（诚实标记）：
    阈值 = 权证标的池日度 RV20 中位的**滚动 250 日** 33% / 67% 分位。

    2026-12-07 修正：此前用全样本分位，等于用 2026-12 的数据去判 2026-01
    的区制——典型前视。实测 229 个交易日里 38 天标签不同（一致率 83.4%），
    且 2026-12-01~12-04 会从「高波期」变「中波期」，即当时的高波期闸门
    触发原因是前视，不是当时的市场状态。

    这是【样本内】分位，不是市场公认常数，只回答
    「相对于过去 250 个交易日，现在算安静还是吵闹」。
"""
from __future__ import annotations

from . import dwcore

import math
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
# 数据统一放在 <repo>/data/lens3（不入库），路径由 dwcore 决定，
# 避免这里再算一遍导致和 dwcore 不一致。
OUT = dwcore.OUT
KL = dwcore.KL

# 各区制实测强度（regime_ic，统一口径=标的等权区制，20/40/60 日持有）
# 诚实标记：低波期只有 39 天样本，高波期 107 天，中波期 83 天。
# 20 日持有下三者差异很小（0.074/0.100/0.075），区制不构成禁用理由。
# 唯一稳健的差异：高波期 40 日以上会失效。
IC_BY_REGIME = {
    "低波期": dict(ic20=0.074, t20=4.2, ic40=0.090, t40=4.9,
                   ic60=0.075, t60=4.2, n=39,
                   verdict="20/40/60 日都可用"),
    "中波期": dict(ic20=0.100, t20=6.3, ic40=0.102, t40=8.4,
                   ic60=0.064, t60=6.0, n=83,
                   verdict="最强区制，20~60 日都可用"),
    "高波期": dict(ic20=0.075, t20=4.6, ic40=0.013, t40=0.9,
                   ic60=-0.020, t60=-1.6, n=107,
                   verdict="只能用 20 日；40 日失效，60 日反向"),
}


def warrant_universe() -> set:
    """有权证的标的集合。

    以前读 panel_v2.pkl（已废弃的 dw2.py 的产物）。
    现在统一走 dwcore.build_panel()，不再依赖任何已归档模块的中间文件。
    """
    try:
        from . import dwcore
        d = dwcore.build_panel()
        return set(d.underlying.unique())
    except Exception:  # noqa: BLE001
        return set()


def vol_series(codes: set, tag: str) -> pd.Series:
    # 2026-12-08：缓存必须按日线指纹自失效。
    # 此前只要文件存在就返回，于是 mktvol_warrant/all 一直停在 12-04，
    # _attach_regime 给 12-07 的每一行都映射成 NaN → 屏幕报「区制未知」
    # → 规则按不可执行处理（安全，但等于每天都没有候选）。
    from . import dwcore as _dc
    cache = os.path.join(OUT, f"mktvol_{tag}.pkl")
    sf = cache + ".stamp"
    kstamp = _dc.kline_stamp()
    if os.path.exists(cache) and os.path.exists(sf):
        try:
            old_stamp = open(sf, encoding="utf-8").read().strip()
        except OSError:
            old_stamp = ""
        if old_stamp == kstamp:
            return pd.read_pickle(cache)
    cols = []
    for c in codes:
        f = os.path.join(KL, f"{c}.csv")
        if not os.path.exists(f):
            continue
        try:
            d = pd.read_csv(f)
            col = "adj" if "adj" in d.columns else "px"
            s = d.dropna(subset=[col])
            if len(s) < 60:
                continue
            s = s.assign(date=pd.to_datetime(s["date"])).sort_values("date")
            r = s.set_index("date")[col].pct_change()
            rv = r.rolling(20).std() * math.sqrt(252) * 100
            rv.name = c
            cols.append(rv)
        except Exception:  # noqa: BLE001
            continue
    if not cols:
        return pd.Series(dtype=float)
    m = pd.concat(cols, axis=1)
    # 要求每日至少有 60% 的标的可用，避免早期样本过薄
    series = m.median(axis=1)
    cnt = m.notna().sum(axis=1)
    series = series[cnt >= max(10, int(len(cols) * 0.6))].dropna()
    series.to_pickle(cache)
    with open(sf, "w", encoding="utf-8") as _f:
        _f.write(kstamp)
    return series


def classify(v: float, lo: float, hi: float) -> str:
    if pd.isna(v) or pd.isna(lo) or pd.isna(hi):
        return np.nan
    return "低波期" if v <= lo else ("高波期" if v >= hi else "中波期")


# 滚动分位口径（2026-12-07 起）：t 时刻的阈值只用 t 及之前的历史。
# 旧口径用全样本分位，等于用 2026-12 的数据去判 2026-01 的区制——
# 实测影响很大：229 个交易日里 38 天标签不同（一致率 83.4%），
# 且 2026-12-01~12-04 会从「高波期」变成「中波期」，
# 也就是说「高波期闸门」当时触发的原因是前视，不是当时的市场状态。
ROLL_WIN = 250      # 滚动窗口（交易日）
ROLL_MIN = 120      # 最少历史天数，不足则阈值 NaN、区制未知


def thresholds(s: pd.Series, win: int = ROLL_WIN,
               minp: int = ROLL_MIN) -> tuple:
    """逐日 33%/67% 分位阈值（只用当日及以前的历史，无前视）。"""
    lo = s.rolling(win, min_periods=minp).quantile(1 / 3)
    hi = s.rolling(win, min_periods=minp).quantile(2 / 3)
    return lo, hi


def stable_regime(s: pd.Series, lo, hi, smooth: int = 5,
                  confirm: int = 3) -> pd.Series:
    """5 日均值判定 + 连续 3 日同侧才确认，避免日度翻转。

    lo / hi 可以是标量（全样本口径）或与 s 等长的 Series（滚动口径）。
    """
    sm = s.rolling(smooth, min_periods=1).mean()
    if np.isscalar(lo) and np.isscalar(hi):
        raw = sm.apply(lambda x: classify(x, lo, hi))
    else:
        lo_s = (lo if isinstance(lo, pd.Series)
                else pd.Series(lo, index=s.index)).reindex(sm.index)
        hi_s = (hi if isinstance(hi, pd.Series)
                else pd.Series(hi, index=s.index)).reindex(sm.index)
        raw = pd.Series(
            [classify(v, a, b) for v, a, b in zip(sm.values, lo_s.values,
                                                  hi_s.values)],
            index=sm.index)
    out = []
    cur = None
    run_v, run_n = None, 0
    for v in raw:
        same = (v == run_v) or (pd.isna(v) and pd.isna(run_v))
        run_n = run_n + 1 if same else 1
        run_v = v
        if cur is None:
            cur = v
        elif run_v is not cur and not pd.isna(run_v) and run_n >= confirm:
            cur = run_v
        out.append(cur)
    return pd.Series(out, index=raw.index)


def main():
    wu = warrant_universe()
    if not wu:
        print("读不到权证面板，先运行 python -m lens3.dwcore "
              "（或检查 out/panel_core.pkl 是否可生成）")
        return None

    sw = vol_series(wu, "warrant")          # 权证标的池 —— 信号真正作用的池子
    all_codes = {f[:-4] for f in os.listdir(KL) if f.endswith(".csv")}
    sa = vol_series(all_codes, "all")       # 全市场，仅供对照

    if not len(sw):
        print("权证标的池波动序列为空")
        return None

    # 滚动分位阈值：t 时刻只用 t 及以前的历史（2026-12-07 起，消除前视）
    lo_s, hi_s = thresholds(sw)
    lo, hi = float(lo_s.iloc[-1]), float(hi_s.iloc[-1])
    cur = float(sw.iloc[-1])
    d0 = sw.index[-1]
    reg = stable_regime(sw, lo_s, hi_s)
    regime = reg.iloc[-1]
    sm5 = float(sw.tail(5).mean())
    info = IC_BY_REGIME[regime]
    pct = (sw <= cur).mean() * 100

    print("=" * 86)
    print(f"区制监控 v2   数据日 {d0.date()}")
    print("=" * 86)
    print(f"  池子：有权证发行的标的 {len(wu)} 个"
          f"（实际可用 {sw.notna().sum() and len(sw)} 天历史）")
    print()
    print(f"  当前 RV20 中位（权证池）   {cur:5.1f}%   历史分位 {pct:.0f}%")
    print(f"  5 日均值                  {sm5:5.1f}%   ← 判定用这个")
    if len(sa):
        print(f"  当前 RV20 中位（全市场）   {sa.iloc[-1]:5.1f}%   ← 仅对照")
        print(f"    两者差 {sa.iloc[-1] - cur:+.1f}pp，"
              f"说明权证标的的波动{'低于' if sa.iloc[-1] > cur else '高于'}全市场")
    print()
    print(f"  阈值（滚动 {ROLL_WIN} 日 33% / 67% 分位）  {lo:.1f}% / {hi:.1f}%")
    print(f"  → 区制【{regime}】")
    print(f"     20 日 IC {info['ic20']:+.3f} (t={info['t20']:+.1f})   "
          f"40 日 {info['ic40']:+.3f} (t={info['t40']:+.1f})   "
          f"60 日 {info['ic60']:+.3f} (t={info['t60']:+.1f})")
    print(f"     样本 {info['n']} 天   →  {info['verdict']}")

    if cur > hi or (cur > hi - 1):
        print(f"\n  处于高波区间（超阈值 {cur - hi:+.1f}pp）")
    print(f"  距低波阈值 {cur - lo:+.1f}pp")

    print()
    print("  最近 15 个交易日（5 日均值，阈值逐日滚动）：")
    sm = sw.rolling(5, min_periods=1).mean()
    for dt in sw.index[-15:]:
        v, m5 = sw.loc[dt], sm.loc[dt]
        l_d, h_d = lo_s.loc[dt], hi_s.loc[dt]
        if pd.isna(h_d):
            mark = ""
        else:
            mark = "◀低" if m5 <= l_d else ("◀高" if m5 >= h_d else "")
        print(f"    {dt.date()}  {v:5.1f}%  5日均 {m5:5.1f}%  "
              f"阈值 {l_d:.1f}/{h_d:.1f}  {mark}")

    print()
    print("  区制历史（已平滑，最近 8 次切换）：")
    chg = reg[reg != reg.shift()]
    for dt, v in chg.tail(8).items():
        print(f"    {dt.date()}  {v}")

    # 各段时间占比
    print()
    counts = reg.value_counts()
    for k in ("低波期", "中波期", "高波期"):
        n = counts.get(k, 0)
        print(f"  {k}  天数 {n:3d}  ({n/len(reg)*100:.0f}%)")

    print()
    print("=" * 86)
    print("使用条件")
    print("=" * 86)
    print(f"  持有期  20 个交易日        ← 唯一硬约束，三个区制都必须遵守")
    if regime == "高波期":
        print(f"          当前高波期：40 日 IC 掉到 +0.013，60 日 −0.020（反向）")
        print(f"          → 绝不能拖过 20 日")
    else:
        print(f"          当前{regime}：20~60 日均可用")
    print("  回看窗  RV20 或三窗口最小值（RV120 明显更差）")
    print("  剩余期  25~60 天最强，150 天+ 最弱")
    print("  成本    单边 ≤1.0%（盈亏平衡点约 1.2%）")
    print()
    print("  区制不构成禁用理由：20 日持有下三类 IC 为 0.074/0.100/0.075，")
    print("  差异远小于持有期造成的差异（60 日会掉到 0.023）。")
    print()
    print("  诚实标记：阈值与强度均来自 2026 年 12 个月样本；")
    print("  低波期仅 39 天、中波 83 天、高波 107 天，均不足以跨周期外推。")

    print()
    print(f"[区制] {d0.date()} 权证池RV20中位 {cur:.1f}% (5日均 {sm5:.1f}%) "
          f"→ {regime}  阈值 {lo:.1f}/{hi:.1f}  "
          f"20日IC {info['ic20']:+.3f}  {info['verdict']}")
    return dict(date=str(d0.date()), regime=regime, vol=cur, ma5=sm5,
                lo=lo, hi=hi, ic20=info["ic20"], action=info["verdict"])


def main_quiet() -> dict:
    """只算不打印，供每日检查调用。"""
    wu = warrant_universe()
    sw = vol_series(wu, "warrant")
    if not len(sw):
        return dict(date="", regime="未知", vol=float("nan"),
                    ma5=float("nan"), lo=float("nan"), hi=float("nan"),
                    ic20=float("nan"))
    lo_s, hi_s = thresholds(sw)
    lo, hi = float(lo_s.iloc[-1]), float(hi_s.iloc[-1])
    cur = float(sw.iloc[-1])
    sm5 = float(sw.tail(5).mean())
    regime = stable_regime(sw, lo_s, hi_s).iloc[-1]
    info = IC_BY_REGIME[regime]
    return dict(date=str(sw.index[-1].date()), regime=regime, vol=cur,
                ma5=sm5, lo=lo, hi=hi, ic20=info["ic20"])


if __name__ == "__main__":
    main()
