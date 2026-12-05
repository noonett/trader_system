# -*- coding: utf-8 -*-
"""lens3.core —— 三层数据架构的最小实现。

纪律：
    L1  Fact      事实，无解释，必须带 source + asof
    L2  Metric    确定性计算，禁止出现主观词
    L3  View      方向判断，必须显式声明并可事后打分

工具选择（正股/权证/期权）是 L3 的子问题，不是 L2。
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import json
import math
import os
import uuid
from typing import Literal, Optional

# ---------------------------------------------------------------- L1 基础数据


@dataclasses.dataclass(frozen=True)
class Fact:
    """L1：一条不可再分的事实。"""

    code: str
    field: str                  # price / bps / eps / strike / ratio / expiry ...
    value: object
    asof: str                   # 数据所属时点 YYYY-MM-DD
    source: str                 # tencent / akshare / sina ...
    kind: Literal["quote", "financial", "terms"] = "quote"

    def key(self) -> tuple:
        return (self.code, self.field, self.asof, self.source)


# ---------------------------------------------------------------- L2 领域数据


@dataclasses.dataclass(frozen=True)
class Metric:
    """L2：由 L1 确定性计算出的指标。"""

    code: str
    name: str                   # pb / roe / iv / delta ...
    value: Optional[float]
    formula: str                # 可复算的公式描述
    inputs: tuple = ()          # 依赖的 Fact key
    asof: str = ""

    def __post_init__(self):
        banned = ("值得", "建议", "看好", "高估", "低估", "应该", "推荐")
        if any(b in self.formula for b in banned):
            raise ValueError(f"L2 指标公式中不得出现主观词：{self.formula}")


# ---------------------------------------------------------------- L3 方向数据


@dataclasses.dataclass
class View:
    """L3：一个可被事后打分的方向判断。

    除了方向，还必须记录「为什么」和「什么会证明我错」——
    没有这两项，账本只能记对错，不能积累经验。
    """

    target: str
    direction: Literal["up", "down", "flat"]
    magnitude_pct: float        # 预期幅度（绝对值的百分数）
    horizon_days: int
    basis: str                  # 一句话触发依据（引用 L2 指标名）
    confidence: float           # 0-1 自评置信度
    # —— 以下为可选的完整记录
    thesis: str = ""            # 完整推理：为什么是这个方向
    instrument: str = ""        # 用什么表达（正股/权证代码/期权）
    instrument_params: str = ""  # 行权价、换股比率、IV、有效杠杆
    invalidation: str = ""      # 什么情况下这个判断作废
    conflict: str = ""          # 与既有规则/观点的冲突说明
    created: str = dataclasses.field(
        default_factory=lambda: dt.date.today().isoformat())
    view_id: str = dataclasses.field(default_factory=lambda: uuid.uuid4().hex[:12])
    status: Literal["open", "scored"] = "open"
    outcome: Optional[dict] = None

    def signed_move(self) -> float:
        return self.magnitude_pct if self.direction == "up" else -self.magnitude_pct


# ---------------------------------------------------------------- 工具表达


def payoff_stock(view: View, cost_pct: float = 0.0) -> dict:
    """用正股表达观点：收益 = 方向幅度 − 成本（借券费/资金成本）。

    注意：做空正股的亏损没有理论上限（股价可以无限上涨），
    因此 max_loss_pct 记 None，而不是 -100%。
    """
    short = view.direction == "down"
    return {
        "instrument": "正股（融券）" if short else "正股（买入）",
        "ret_pct": view.signed_move() - cost_pct,
        "max_loss_pct": None if short else -100.0,
        "max_loss_note": ("做空正股亏损无上限：股价可无限上涨"
                          if short else "买入正股最大亏损为全部本金"),
        "time_decay_per_day_pct": 0.0,
        "leverage": 1.0,
        "note": "无归零风险，可无限持有；成本为借券费+资金成本",
    }


def payoff_warrant(view: View, spot: float, strike: float, ratio: float,
                   mid: float, call: bool, delta_val: float,
                   theta_per_day_pct: float) -> dict:
    """用权证表达观点：**按到期实际结算价计算**，不用线性 Delta 近似。"""
    move = view.signed_move() / 100.0
    st = spot * (1 + move)
    intrinsic = (max(st - strike, 0.0) if call else max(strike - st, 0.0)) / ratio
    ret = (intrinsic / mid - 1) * 100
    eff_lev = (spot / (mid * ratio)) * delta_val
    return {
        "instrument": "权证",
        "ret_pct": ret,
        "terminal_price": round(st, 2),
        "intrinsic_per_warrant": round(intrinsic, 4),
        "max_loss_pct": -100.0,
        "time_decay_per_day_pct": theta_per_day_pct,
        "leverage": round(eff_lev, 2),
        "note": "按到期结算价计算；归零风险；未计价差与流动性",
    }


def compare_instruments(view: View, warrant: Optional[dict] = None,
                        borrow_cost_annual_pct: float = 3.0) -> list[dict]:
    """同一个 View，比较不同工具表达。"""
    days = max(view.horizon_days, 1)
    stock_cost = borrow_cost_annual_pct * days / 365.0
    out = [payoff_stock(view, stock_cost)]
    if warrant:
        out.append(payoff_warrant(view, **warrant))
    for r in out:
        r["ret_pct"] = round(r["ret_pct"], 2)
    return out


# ---------------------------------------------------------------- L3 账本


class Ledger:
    """所有 View 必须登记，事后打分。没有账本就没有学习。"""

    def __init__(self, path: str):
        self.path = path
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self.rows: list[dict] = []
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.rows = json.load(f)

    def add(self, v: View) -> str:
        self.rows.append(dataclasses.asdict(v))
        self._save()
        return v.view_id

    def score(self, view_id: str, realized_pct: float) -> dict:
        """realized_pct 为标的期间涨跌幅（%）。"""
        for r in self.rows:
            if r["view_id"] != view_id:
                continue
            hit = (realized_pct < 0) if r["direction"] == "down" else (realized_pct > 0)
            r["status"] = "scored"
            r["outcome"] = {"realized_pct": realized_pct, "hit": bool(hit)}
            self._save()
            return r["outcome"]
        raise KeyError(view_id)

    def stats(self) -> dict:
        """total=全部登记数；n=已打分数；hit_rate 只算已打分的。"""
        sc = [r for r in self.rows if r["status"] == "scored"]
        total, op = len(self.rows), sum(1 for r in self.rows if r["status"] == "open")
        if not sc:
            return {"total": total, "n": 0, "open": op, "hit_rate": None}
        hits = sum(1 for r in sc if r["outcome"]["hit"])
        return {"total": total, "n": len(sc), "open": op,
                "hit_rate": round(hits / len(sc), 3)}

    def find_open(self, target: str) -> dict | None:
        """返回该标的尚未打分的 View（用于幂等检查）。"""
        for r in self.rows:
            if r["target"] == target and r["status"] == "open":
                return r
        return None

    def _save(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.rows, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- 权证数学


def ncdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(spot: float, k: float, t: float, sig: float, call: bool,
       r: float = 0.04, q: float = 0.01) -> float:
    if t <= 0 or sig <= 0:
        return max(0.0, (spot - k) if call else (k - spot))
    d1 = (math.log(spot / k) + (r - q + 0.5 * sig ** 2) * t) / (sig * math.sqrt(t))
    d2 = d1 - sig * math.sqrt(t)
    if call:
        return spot * math.exp(-q * t) * ncdf(d1) - k * math.exp(-r * t) * ncdf(d2)
    return k * math.exp(-r * t) * ncdf(-d2) - spot * math.exp(-q * t) * ncdf(-d1)


def delta(spot: float, k: float, t: float, sig: float, call: bool,
          r: float = 0.04, q: float = 0.01) -> float:
    if t <= 0 or sig <= 0:
        return (1.0 if spot > k else 0.0) if call else (-1.0 if spot < k else 0.0)
    d1 = (math.log(spot / k) + (r - q + 0.5 * sig ** 2) * t) / (sig * math.sqrt(t))
    return (math.exp(-q * t) * ncdf(d1)) if call else (-math.exp(-q * t) * ncdf(-d1))


def theta_per_day(spot: float, k: float, t: float, sig: float, call: bool,
                  r: float = 0.04, q: float = 0.01) -> float:
    """每日期权价值衰减占当前权利金的比例（%）。"""
    p0 = bs(spot, k, t, sig, call, r, q)
    if p0 <= 0 or t <= 1 / 365:
        return -100.0
    p1 = bs(spot, k, t - 1 / 365, sig, call, r, q)
    return (p1 / p0 - 1) * 100
