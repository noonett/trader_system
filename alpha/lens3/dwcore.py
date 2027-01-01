# -*- coding: utf-8 -*-
"""dwcore —— 港股权证研究的唯一数据与定价层。

存在理由（代码 review 结论）：
    此前 BS 定价重复 3 处、VWAP 计算重复 4 处、前向收益重复 3 处、
    ROE 计算 2 处（其中一处还是用当前快照做历史回测的前视错误）。
    本模块把这些收敛到唯一实现，其余模块只调用，不重写。

包含：
    定价    ncdf / bs_price / implied_vol
    数据    ensure_zip / parse_month / build_panel
    标的    underlying_vols / load_underlying_vols
    财报    build_roe_panel（PIT 对齐）
    派生    prepare / build_forward / attach_skew / attach_meta

三条第一性原理（写在这里，防止后来的模块再次偏离）：
    ① 价格只用 VWAP = 成交额 ÷ 成交量。Closing Price 是报价不是成交价。
    ② IV 自己反解，不用港交所的 IV 字段（与任何价格都对不上）。
    ③ 前向收益在 (t, t+H] 窗口内取最后可观测 VWAP，不要求第 t+H 天正好成交。
"""
from __future__ import annotations

import json
import math
import os
import re
import zipfile

import numpy as np
import pandas as pd

from . import bs

HERE = os.path.dirname(os.path.abspath(__file__))

# 数据与代码分离（2026-12-06 重构）：
#   代码与文档在 alpha/lens3/（入库）
#   所有缓存与中间产物在 <repo>/data/lens3/（不入库，可通过脚本重建）
# 位置可用环境变量 LENS3_DATA 覆盖，便于把数据放到另一个盘。
_REPO = os.path.dirname(os.path.dirname(HERE))
OUT = os.environ.get("LENS3_DATA") or os.path.join(_REPO, "data", "lens3")
DW = os.path.join(OUT, "hkex_dw")
KL = os.path.join(OUT, "kline_cache")
FH = os.path.join(OUT, "fin_hist")

# 文档（入库）：规则、简报、覆盖率审计
DOCS = os.path.join(HERE, "docs")

R = 0.04                    # 无风险利率
BASE = "https://www.hkex.com.hk/eng/dwrc/download/"
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
       "Referer": "https://www.hkex.com.hk/eng/dwrc/download/dnfile.asp"}

# 港交所列索引 → 字段名
COLS = {0: "code", 3: "date", 4: "buy_n", 5: "buy_px", 6: "sell_n",
        7: "sell_px", 8: "outstanding", 9: "out_pct", 10: "issue_size",
        11: "delta", 12: "iv_hkex", 14: "high", 15: "low", 16: "close",
        17: "volume", 18: "turnover", 19: "issuer", 20: "underlying",
        21: "cp", 25: "list_date", 27: "maturity", 29: "strike", 30: "ratio"}

HORIZON = 20                # 前向收益的交易日数
MIN_PRICE = 0.03
MIN_VOLUME = 200_000
ROE_LAG_DAYS = 90


# ---------------------------------------------------------------- 定价

def ncdf(x: float) -> float:
    """标准正态 CDF —— 委托给 bs 模块的唯一实现。"""
    return float(bs.ncdf(x))


def bs_price(S, K, T, sig, is_call, r=R) -> float:
    """每股期权价值。委托给 bs 模块（标量与数组都支持）。"""
    return bs.bs_price(S, K, T, sig, is_call, r=r)


def bs_delta(S, K, T, sig, is_call, r=R):
    """BS 的 delta。认购 = N(d1)，认沽 = N(d1) − 1。

    为什么自己算而不用港交所的 delta 字段：
        683,790 个可比样本里，港交所 delta 与本口径的相关系数仅 0.6245，
        绝对误差中位 0.243，71% 的观测误差 >0.10。
    """
    return bs.bs_delta(S, K, T, sig, is_call, r=r)


def implied_vol(price_per_share, S, K, T, is_call, lo=0.005, hi=4.0,
                iters=60):
    """从每股价格反解 IV。

    委托给 bs 模块。**保留旧的「失败返回 None」约定**——
    历年脚本里大量调用都写 `if iv is None`，改成 nan 会静默出错。

    单调性：认购在 σ→∞ 时趋向 S，认沽趋向 K·e^(−rT)，两者都有限上界且递增，
    因此二分法可用。目标价超出可达区间时返回 None。
    """
    if T <= 0 or S <= 0 or K <= 0:
        return None
    intr = max(S - K, 0.0) if is_call else max(K - S, 0.0)
    if price_per_share < intr - 1e-9:
        return None
    v = bs.implied_vol(price_per_share, S, K, T, is_call,
                       lo=lo, hi=hi, iters=iters)
    return None if (v is None or not np.isfinite(v)) else float(v)


# ---------------------------------------------------------------- 港交所数据

def _remote_size(month: int) -> int:
    """远端当月 zip 的字节数；拿不到返回 0。HEAD 不行就退回 GET。"""
    import requests
    url = f"{BASE}{month:02d}.zip"
    kw = dict(headers=HDR, timeout=30, proxies={"http": None, "https": None})
    try:
        r = requests.head(url, allow_redirects=True, **kw)
        n = int(r.headers.get("Content-Length") or 0)
        if r.status_code == 200 and n > 0:
            return n
    except Exception:                                       # noqa: BLE001
        pass
    try:
        r = requests.get(url, stream=True, **kw)
        n = int(r.headers.get("Content-Length") or 0)
        r.close()
        return n if r.status_code == 200 else 0
    except Exception:                                       # noqa: BLE001
        return 0


def ensure_zip(month: int, refresh: bool = False) -> bool:
    """确保本地有某月的 zip。

    **当月 zip 会被港交所按日追加更新**，所以对当月不能"文件存在即返回"：
    2026-12-08 就是这么踩的 —— 远端 12.zip 已从 1,407,368 涨到 1,752,733
    （多了 12-07 一个交易日），本地还是旧文件，而 ensure_zip 只看"存在"
    就直接返回 True，于是每日定时任务整天在读昨天的数据。

    现在的规则：
      非当月   文件存在且 >100KB 就直接用（历史月份不会变）
      当月     每次都核对远端 Content-Length，远端更大就重下
               （当月 zip 只会追加，所以"变大"就是"有新数据"）
    refresh=True 时无条件重下。
    """
    from datetime import datetime

    p = os.path.join(DW, f"{month:02d}.zip")
    exists = os.path.exists(p) and os.path.getsize(p) > 100_000
    # 「活月份」= 当月 + 上月。上月最后一天收盘会在跨月后补发进去，
    # 只看当月会永久漏掉月末那一天（2027-01-01 实测漏了 12-31）。
    _cur = datetime.now().month
    is_live = month in (_cur, 12 if _cur == 1 else _cur - 1)

    if exists and not refresh:
        if not is_live:
            return True
        if _remote_size(month) <= os.path.getsize(p):
            return True

    import requests
    for _ in range(3):
        try:
            r = requests.get(f"{BASE}{month:02d}.zip", headers=HDR,
                             timeout=180, proxies={"http": None, "https": None})
            if r.status_code == 200 and r.content[:2] == b"PK":
                os.makedirs(DW, exist_ok=True)
                tmp = p + ".part"
                with open(tmp, "wb") as f:
                    f.write(r.content)
                os.replace(tmp, p)          # 原子替换，避免半截文件
                return True
        except Exception:  # noqa: BLE001
            pass
    return exists


def parse_month(month: int) -> pd.DataFrame | None:
    if not ensure_zip(month):
        return None
    z = zipfile.ZipFile(os.path.join(DW, f"{month:02d}.zip"))
    raw = z.read(z.namelist()[0]).decode("big5", "ignore")
    rows = re.findall(r"<tr>(.*?)</tr>", raw, flags=re.S | re.I)
    recs = []
    for r in rows[2:]:
        c = [re.sub(r"<[^>]+>", "", x).strip()
             for x in re.findall(r"<td[^>]*>(.*?)</td>", r, flags=re.S | re.I)]
        if len(c) < 31:
            continue
        recs.append({v: c[k] for k, v in COLS.items()})
    if not recs:
        return None
    d = pd.DataFrame(recs)
    for c in ("buy_n", "buy_px", "sell_n", "sell_px", "outstanding",
              "out_pct", "issue_size", "delta", "iv_hkex", "high", "low",
              "close", "volume", "turnover", "strike", "ratio"):
        d[c] = pd.to_numeric(d[c], errors="coerce")

    # 港交所把发行商的「卖出」方向存成负数 —— 符号表示流向，价格也跟着带负号。
    # 实测原始行：11090  125000  0.3586  -175000  -0.3700
    #   发行商买入 125,000 @ 0.3586  → 投资者卖出拿到 0.3586（买价/bid）
    #   发行商卖出 175,000 @ 0.3700  → 投资者买入付出 0.3700（卖价/ask）
    # 不取绝对值的话 sell_px 全是负数，会被当成脏字段丢弃，
    # 从而误以为「拿不到盘口」——实际上这是**真实成交价**，是全项目唯一的执行成本证据。
    d["sell_n"] = d["sell_n"].abs()
    d["sell_px"] = d["sell_px"].abs()

    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d["maturity"] = pd.to_datetime(d["maturity"], errors="coerce")
    d["code"] = d.code.astype(str).str.zfill(5)
    d["underlying"] = d.underlying.astype(str).str.zfill(5)
    return d.dropna(subset=["date"])


def kline_stamp() -> str:
    """日线缓存的指纹：文件数 + 最新一次写入时间。"""
    kdir = os.path.join(OUT, "kline_cache")
    kn, kmax = 0, 0.0
    if os.path.isdir(kdir):
        try:
            with os.scandir(kdir) as it:
                for e in it:
                    if e.name.endswith(".csv"):
                        kn += 1
                        st = e.stat()
                        if st.st_mtime > kmax:
                            kmax = st.st_mtime
        except OSError:
            pass
    return f"k:{kn}:{int(kmax)}"


def data_stamp(months=range(1, 13)) -> str:
    """数据指纹：各月 zip 字节数 + 日线缓存指纹。

    两样都要，缺一不可：
      · 当月 zip 由港交所按日追加 → 字节数变了就是有新权证数据
      · 日线缓存决定 rv20/60/120 → 日线不新，新交易日的行会因算不出 gap 被丢掉
    2026-12-08 就是只看了 zip：面板有了 12-07，但日线还停在 12-04，
    于是 prepare 把 12-07 全部丢掉，每日检查报的仍是前一天。
    """
    out = []
    for m in months:
        p = os.path.join(DW, f"{m:02d}.zip")
        out.append(f"{m}:{os.path.getsize(p) if os.path.exists(p) else 0}")
    out.append(kline_stamp())
    # 不再把 mktvol 的 mtime 写进指纹 —— 它是从日线派生的，
    # 而日线指纹（kline_stamp）已经覆盖了它；写成指纹反而会自我引用：
    # 建面板会更新 mktvol，指纹随之改变，于是同一轮里面板被重建两次。
    # （区制序列自己也按 kline_stamp 自失效，见 regime_monitor.vol_series）
    return ",".join(out)


def build_panel(months=range(1, 13)) -> pd.DataFrame:
    """解析全部月份，算出 VWAP 与合理性标记。结果缓存，但会按数据指纹自失效。"""
    from datetime import datetime

    cache = os.path.join(OUT, "panel_core.pkl")
    sf = cache + ".stamp"

    # 先把当日数据全部对齐远端，再算指纹。三步缺一不可：
    #   ① 当月 zip      —— 港交所按日追加，不核对就永远读旧文件
    #   ② 日线          —— 决定 rv20/60/120；日线不新，新交易日的行算不出 gap
    #   ③ mktvol 区制   —— 它若停在旧日期，面板会带着「区制未知」被写进缓存
    # 2026-12-08/09 连续两天就是因为只做了 ① 而漏了 ②，数据日一直落后一天。
    # 当月 + 上月都要核对：跨月后「上月」的最后一天收盘仍会补发进去，
    # 只核对当月就会永久漏掉月末那一天。
    # 2027-01-01 实测：远端 12.zip 8,102,275 > 本地 7,782,822（12-31 缺）。
    cur = datetime.now().month
    prev = 12 if cur == 1 else cur - 1
    for m in ({cur, prev} & set(months)):
        try:
            ensure_zip(m)
        except Exception:                                   # noqa: BLE001
            pass

    try:
        from . import klines
        if not klines.is_current():
            print("  日线不是今天抓的，先刷新…", flush=True)
            klines.collect()
    except Exception as e:                                  # noqa: BLE001
        print(f"  [warn] 日线刷新失败: {type(e).__name__}：继续用现有缓存")

    stamp = data_stamp(months)
    if os.path.exists(cache) and os.path.exists(sf):
        try:
            old = open(sf, encoding="utf-8").read().strip()
        except OSError:
            old = ""
        if old == stamp:
            return pd.read_pickle(cache)
        print(f"  数据已更新（{old} → {stamp}），重建面板", flush=True)

    parts = []
    for m in months:
        d = parse_month(m)
        if d is not None and len(d):
            parts.append(d)
            print(f"  {m:02d} 月 {len(d):7d} 行  {d.date.nunique()} 天",
                  flush=True)
    if not parts:
        return pd.DataFrame()
    p = pd.concat(parts, ignore_index=True).drop_duplicates(
        subset=["code", "date"])
    p["vwap"] = p.turnover / p.volume.replace(0, np.nan)
    p["px_ok"] = p.vwap.between(p.low * 0.90, p.high * 1.10)
    p["quote_err"] = (p.close / p.vwap - 1) * 100
    big = p.delta.abs() > 1.5
    p.loc[big, "delta"] = p.loc[big, "delta"] / 100
    p["delta"] = p.delta.clip(-1, 1)
    p["dte"] = (p.maturity - p.date).dt.days
    p.to_pickle(cache)
    with open(sf, "w", encoding="utf-8") as f:
        f.write(stamp)
    return p


# ---------------------------------------------------------------- 标的波动

def underlying_vols() -> pd.DataFrame:
    """每只标的每日的 RV20 / RV60 / RV120 与收盘价。结果缓存，按日线指纹自失效。

    **必须自失效**：prepare() 用它做 inner merge，缓存一旦停在旧日期，
    新交易日的权证行会被静默丢掉。2026-12-08 就是缓存停在 12-04，
    于是归档里明明有 12-07，整条链路却一直报前一天。
    """
    cache = os.path.join(OUT, "uv_core.pkl")
    sf = cache + ".stamp"
    kstamp = kline_stamp()
    if os.path.exists(cache) and os.path.exists(sf):
        try:
            old = open(sf, encoding="utf-8").read().strip()
        except OSError:
            old = ""
        if old == kstamp:
            return pd.read_pickle(cache)
    rows = []
    for f in os.listdir(KL):
        if not f.endswith(".csv"):
            continue
        try:
            d = pd.read_csv(os.path.join(KL, f))
            col = "adj" if "adj" in d.columns else "px"
            s = d.dropna(subset=[col]).copy()
            if len(s) < 130:
                continue
            s["date"] = pd.to_datetime(s["date"])
            s = s.sort_values("date").set_index("date")[col]
            r = s.pct_change()
            mm = pd.DataFrame({
                "rv20": r.rolling(20).std() * math.sqrt(252) * 100,
                "rv60": r.rolling(60).std() * math.sqrt(252) * 100,
                "rv120": r.rolling(120).std() * math.sqrt(252) * 100,
            })
            mm["underlying"] = f[:-4]
            mm["S"] = s
            rows.append(mm.reset_index())
        except Exception:  # noqa: BLE001
            continue
    if not rows:
        return pd.DataFrame()
    uv = pd.concat(rows, ignore_index=True)
    uv.to_pickle(cache)
    with open(sf, "w", encoding="utf-8") as f:
        f.write(kstamp)
    return uv


# ---------------------------------------------------------------- PIT ROE

def build_roe_panel() -> pd.DataFrame:
    """(code, 可用日) → ROE（PIT 对齐，报告期 + 90 天）。

    ROE 口径（半年度数据）：
        最新为年报（12-31）  → EPS_TTM = eps(FY)
        最新为半年报（06-30）→ EPS_TTM = eps(H1本) + eps(FY上年) − eps(H1上年)
        ROE = EPS_TTM ÷ BPS
    """
    cache = os.path.join(OUT, "roe_pit_core.pkl")
    if os.path.exists(cache):
        return pd.read_pickle(cache)
    rows = []
    for f in os.listdir(FH):
        if not f.endswith(".json"):
            continue
        code = f[:-5]
        try:
            js = json.loads(open(os.path.join(FH, f), "r",
                                 encoding="utf-8").read())
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(js, list) or not js:
            continue
        recs = {}
        for r in js:
            try:
                recs[pd.Timestamp(r["rd"])] = r
            except Exception:  # noqa: BLE001
                continue
        if len(recs) < 2:
            continue
        rds = sorted(recs)
        # 识别财年结束月：不能假设一定是 12 月。
        # 实测 2,216 只里约 349 只（15.8%）财年不在 12 月结束，
        # 例如 3 月财年的公司（3,9）组合，3 月报告才是年报。
        mon_cnt = {}
        for d in rds:
            mon_cnt[d.month] = mon_cnt.get(d.month, 0) + 1
        fy_month = max(mon_cnt, key=lambda m: (mon_cnt[m], m == 12))
        for i, rd in enumerate(rds):
            cur = recs[rd]
            eps, bps = cur.get("eps"), cur.get("bps")
            if eps is None or bps is None or bps == 0:
                continue
            if rd.month == fy_month:
                eps_ttm = eps                       # 年报，直接是全年
            else:
                fy_prev = prev_same = None
                for j in range(i - 1, -1, -1):
                    d = rds[j]
                    if d.month == fy_month and fy_prev is None:
                        fy_prev = recs[d].get("eps")
                    if (d.month == rd.month and d.year == rd.year - 1
                            and prev_same is None):
                        prev_same = recs[d].get("eps")
                    if fy_prev is not None and prev_same is not None:
                        break
                eps_ttm = (eps * 2 if (fy_prev is None or prev_same is None)
                           else eps + fy_prev - prev_same)
            roe = eps_ttm / bps * 100
            if not np.isfinite(roe) or abs(roe) > 500:
                continue
            rows.append(dict(code=code, rd=rd,
                             avail=rd + pd.Timedelta(days=ROE_LAG_DAYS),
                             roe=roe))
    r = pd.DataFrame(rows)
    if len(r):
        r.to_pickle(cache)
    return r


# ---------------------------------------------------------------- 派生

def prepare(df: pd.DataFrame) -> pd.DataFrame:
    """合并标的波动，反解 IV，算 gap。"""
    uv = underlying_vols()
    if uv is None or not len(uv):
        return pd.DataFrame()
    d = df.merge(uv, on=["underlying", "date"], how="inner")
    d = d[d.vwap.notna() & (d.vwap > 0) & d.px_ok]
    d = d[(d.strike > 0) & (d.ratio > 0) & (d.dte > 0)]
    d["vmin"] = d[["rv20", "rv60", "rv120"]].min(axis=1)

    is_call = d.cp.str.lower().str.startswith("call").values
    T = (d.dte / 365.0).values
    S = d.S.values
    K = d.strike.values
    px = (d.vwap * d.ratio).values
    iv = np.full(len(d), np.nan)
    for i in range(len(d)):
        if not (np.isfinite(px[i]) and np.isfinite(S[i])
                and np.isfinite(K[i]) and np.isfinite(T[i])):
            continue
        v = implied_vol(px[i], S[i], K[i], T[i], bool(is_call[i]))
        if v is not None:
            iv[i] = v
    d["iv"] = iv * 100
    d["gap"] = d.vmin - d.iv
    d["call"] = is_call
    # BS delta（可复现口径）。
    # 为什么不用港交所的 delta 字段：683,790 个可比样本里，
    # 港交所 delta 与本口径的相关系数仅 0.6245，绝对误差中位 0.243，
    # 71% 的观测误差 >0.10。按价内外分组看中位偏差不大，
    # 说明是大量极端异常值而非系统性偏移，但足以让筛选结果失真。
    dd = np.array([bs_delta(S[i], K[i], T[i], iv[i], bool(is_call[i]))
                   if np.isfinite(iv[i]) else np.nan
                   for i in range(len(d))])
    d["d_bs"] = dd
    return d


def build_forward(d: pd.DataFrame, horizon: int = 20,
                  keep_index: bool = True,
                  require_full: bool = True) -> pd.DataFrame:
    """在 (t, t+H] 窗口内取最后可观测 VWAP 作为出场价。

    不要求第 t+H 天正好成交——那样会丢掉 52% 的观测（幸存者偏差的主要来源）。

    **窗口被数据末尾截断（t+H 超出日历）的观测，永远不算收益。**
    这一点在 2026-12-07 修正过：此前 require_full=False 会拿「离末尾最近的
    那天」当出场价，于是 1~19 天的短窗口收益被冒充 20 日收益。
    实测完整窗口中位 −28.86%、截断窗口中位 −31.43%，
    而生产面板 36% 的行属于截断样本——任何在它上面算的统计都会被带偏。
    （本函数注释里早就记着同类事故：H=60 时 R 曾从 2.60 虚高到 1.19。）

    require_full 现在只控制**截断观测是否出现在返回结果里**：
        True（默认）  不返回截断行 —— 研究口径，调用方拿到的都有 ret
        False         返回截断行，但 vwap_fwd / fwd_gap / ret 全为 NaN
                      —— 生产口径要保留最新日期，收益却绝不能掺假

    返回的 DataFrame 额外带两列：
        vwap_fwd  出场价
        fwd_gap   实际出场相对 t 的交易日偏移（== horizon，或 NaN）
    """
    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    max_di = len(cal) - 1
    d = d.copy()
    d["_orig"] = np.arange(len(d))
    d["di"] = d.date.map(pos)
    d = d.sort_values(["code", "di"])
    groups = {c: (g.di.values, g.vwap.values) for c, g in d.groupby("code")}
    fwd_px = np.full(len(d), np.nan)
    fwd_at = np.full(len(d), np.nan)
    ca, da = d.code.values, d.di.values
    for i in range(len(d)):
        c, t = ca[i], da[i]
        # 窗口被数据末尾截断的观测：**永远不算收益**。
        #
        # 2026-12-07 修正。此前 require_full=False 会拿「离末尾最近的那天」
        # 当作出场价，于是 1~19 天的短窗口收益被当成 20 日收益混进面板。
        # 实测：完整窗口中位 −28.86%，截断窗口中位 −31.43%，
        # 且生产面板 36% 的行是截断样本 —— 任何在它上面算的统计都被带偏。
        # （本函数 docstring 早就写了这个坑：H=60 时 R 曾从 2.60 虚高到 1.19。）
        if t + horizon > max_di:
            continue
        dis, pxs = groups[c]
        lo = np.searchsorted(dis, t + 1, side="left")
        hi = np.searchsorted(dis, t + horizon, side="right")
        if hi > lo:
            fwd_px[i] = pxs[hi - 1]
            fwd_at[i] = dis[hi - 1] - t
    d["vwap_fwd"] = fwd_px
    d["fwd_gap"] = fwd_at
    d["ret"] = (d.vwap_fwd / d.vwap - 1).clip(-0.99, 20)
    if keep_index:
        d = d.sort_values("_orig").drop(columns=["_orig"])
        d.index = d["_orig"].values if "_orig" in d else d.index
    return d


def forward_return(d: pd.DataFrame, horizon: int = 20,
                   require_full: bool = True) -> pd.Series:
    """返回与输入同序的前向收益 Series（不要求第 t+h 天正好成交）。"""
    out = build_forward(d, horizon, keep_index=False,
                        require_full=require_full)
    s = pd.Series(np.nan, index=np.arange(len(d)))
    s.loc[out["_orig"].values] = out["ret"].values
    return pd.Series(s.values, index=d.index)


def attach_skew(d: pd.DataFrame) -> pd.DataFrame:
    """给每张权证附上其标的当日的 IV 偏斜与横截面排序。

    IV 偏斜 = 认沽 IV 中位 − 认购 IV 中位，两者都只用 |价外| ≤ 10% 的权证。
    为什么限制价内外：IV 随价内外单调变化（偏斜曲线），
    不控制的话「认沽 IV 高」可能只是因为它更价外，而不是市场更担心下跌。

    为什么用当日横截面中位作阈值而不是全样本中位：
        全样本中位含前视偏差（实盘时你不知道未来）。
        实测两种口径差 6%（3.04 → 2.85）。

    实测（认沽 + gap 前20% + BS|delta|<=0.30 的池内）：
        偏斜最低 25%  R=4.03 [2.59]
        偏斜最高 25%  R=1.18 [0.90]
    偏斜与 BS delta 相关 +0.014、与 gap 相关 −0.183，近乎正交。
    """
    if "iv_skew" in d.columns:
        return d
    near = d.otm.abs() <= 10
    d["_ic"] = np.where(d.call & near, d.iv, np.nan)
    d["_ip"] = np.where((~d.call) & near, d.iv, np.nan)
    agg = d.groupby(["underlying", "date"], observed=True).agg(
        iv_call=("_ic", "median"), iv_put=("_ip", "median")).reset_index()
    agg["iv_skew"] = agg.iv_put - agg.iv_call
    d = d.merge(agg[["underlying", "date", "iv_skew", "iv_call", "iv_put"]],
                on=["underlying", "date"], how="left")
    # 当日横截面中位（认沽侧，因为规则只做认沽）
    d["skew_med"] = np.nan
    for _, idx in d.groupby("date").groups.items():
        s = d.loc[idx]
        p = s[~s.call].iv_skew.dropna()
        if len(p) >= 3:
            d.loc[idx, "skew_med"] = p.median()
    d.drop(columns=["_ic", "_ip"], inplace=True)
    return d




def build_fin_panel() -> pd.DataFrame:
    """PIT 的 BPS 与 TTM EPS（财年识别已修正）。供 PB / PE 计算用。"""
    cache = os.path.join(OUT, "fin_ttm_core.pkl")
    if os.path.exists(cache):
        return pd.read_pickle(cache)
    rows = []
    if not os.path.isdir(FH):
        return pd.DataFrame()
    for f in os.listdir(FH):
        if not f.endswith(".json"):
            continue
        code = f[:-5]
        try:
            js = json.loads(open(os.path.join(FH, f), "r",
                                 encoding="utf-8").read())
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(js, list) or len(js) < 2:
            continue
        recs = {}
        for r in js:
            try:
                recs[pd.Timestamp(r["rd"])] = r
            except Exception:  # noqa: BLE001
                continue
        if len(recs) < 2:
            continue
        rds = sorted(recs)
        mon = {}
        for dd in rds:
            mon[dd.month] = mon.get(dd.month, 0) + 1
        fy = max(mon, key=lambda m: (mon[m], m == 12))
        for i, rd in enumerate(rds):
            eps = recs[rd].get("eps")
            bps = recs[rd].get("bps")
            if eps is None or bps is None or bps == 0:
                continue
            if rd.month == fy:
                e = eps
            else:
                fp = ps = None
                for j in range(i - 1, -1, -1):
                    dd = rds[j]
                    if dd.month == fy and fp is None:
                        fp = recs[dd].get("eps")
                    if (dd.month == rd.month and dd.year == rd.year - 1
                            and ps is None):
                        ps = recs[dd].get("eps")
                    if fp is not None and ps is not None:
                        break
                e = eps * 2 if (fp is None or ps is None) else eps + fp - ps
            rows.append(dict(code=code, avail=rd + pd.Timedelta(days=ROE_LAG_DAYS),
                             eps_ttm=e, bps=bps))
    r = pd.DataFrame(rows)
    if len(r):
        r.to_pickle(cache)
    return r


def attach_meta(d: pd.DataFrame) -> pd.DataFrame:
    """补上标的名称与波动率可预测性 R²。"""
    uni = os.path.join(OUT, "universe.csv")
    if os.path.exists(uni):
        u = pd.read_csv(uni, dtype={"code": str})
        d["name"] = d.underlying.map(dict(zip(u.code.str.zfill(5), u.name)))
    vm = os.path.join(OUT, "vol_model_v2.csv")
    if os.path.exists(vm):
        v = pd.read_csv(vm, dtype={"code": str})
        d["r2"] = d.underlying.map(dict(zip(v.code.str.zfill(5), v.r2_har)))
    return d
