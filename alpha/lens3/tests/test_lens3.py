# -*- coding: utf-8 -*-
"""lens3 的回归测试（标准库 unittest，零依赖）。

为什么要有这个：这个项目 2026-12-07 之前零测试，
规则改一行、面板改一处，全靠人肉跑一遍看输出。
今天已经踩过三次可以被测试拦下的坑：

  1. select() 的区制闸门是后加的，没有测试保证它真的生效
  2. put_two 的 PERF 数字与实测不一致（改了 put_v5 忘了它）
  3. 展示口径 25% 与规则口径 40% 分叉，简报 15 只 / 规则 24 只

运行：
    python -m unittest discover -s alpha/lens3/tests -t .
"""
import unittest

import numpy as np
import pandas as pd

from alpha.lens3 import sample
from alpha.lens3 import stats as st
from alpha.lens3.screen import tags_of, verdict


def _panel(n: int = 240, regime: str | None = None, call: bool = False):
    """构造一份满足 select() 全部字段要求的最小面板。

    gap 和 iv_skew 必须**有变化**：
      · gap 全相同 → rank(pct) 全并列约 0.5，「前 20%」一条都不命中
      · iv_skew 全 0 → median 也是 0，`< 中位` 一条都不命中
    """
    d = pd.DataFrame({
        "date": pd.Timestamp("2026-01-02"),
        "underlying": ["00001"] * n,
        "call": call,
        "code": [f"{i:05d}" for i in range(n)],
        "name": ["测试权证"] * n,
        "strike": 100.0,
        "S": 100.0,
        "otm": 20.0,          # 价外 20%，落在规则 [0,40] 内
        "dte": 100,           # 落在 [25,250] 内
        "vwap": 0.10,         # >= 0.05
        "price": 0.10,
        "d_bs": -0.20,        # |delta| <= 0.30
        "iv": 50.0,
        "rv20": 60.0, "rv60": 60.0, "rv120": 60.0,
        "gap": np.linspace(1.0, 100.0, n),
        # skew 必须与 gap **反向**：规则要「gap 最高 20% 且 skew 低于中位」，
        # 两者同向递增会让交集恒为空（实测第 7 步掩码归零）。
        "iv_skew": np.linspace(10.0, -10.0, n),
        "skew_med": 0.0,
        "ret": 0.10,
    })
    if regime is not None:
        d["regime"] = regime
    return d


class TestRegimeGate(unittest.TestCase):
    """区制闸门：规则里声明了就不许漏。"""

    def test_high_vol_is_blocked(self):
        d = _panel(regime="高波期")
        self.assertEqual(len(sample.select(d, "put_v5")), 0,
                         "put_v5 带高波期闸门，高波期应为空")

    def test_high_vol_passes_when_gate_removed(self):
        d = _panel(regime="高波期")
        self.assertGreater(len(sample.select(d, "put_v5", exclude_regimes=())),
                           0, "去掉闸门后应有候选")

    def test_normal_vol_passes(self):
        d = _panel(regime="中波期")
        self.assertGreater(len(sample.select(d, "put_v5")), 0,
                           "中波期不在排除列表内，应通过")

    def test_missing_regime_column_raises(self):
        d = _panel(regime=None)
        with self.assertRaises(KeyError):
            sample.select(d, "put_v5")

    def test_call_rule_is_gated_too(self):
        d = _panel(regime="高波期", call=True)
        self.assertEqual(len(sample.select(d, "call_v5")), 0,
                         "call_v5 同样带高波期闸门")


class TestRulesIntegrity(unittest.TestCase):
    """规则表本身的结构约束。"""

    REQUIRED = {"side", "gap_top", "abs_delta_max", "skew_below_median",
                "vwap_min", "dte", "otm_abs_max"}

    def test_every_rule_has_required_keys(self):
        for name, cfg in sample.RULES.items():
            missing = self.REQUIRED - set(cfg)
            self.assertFalse(missing, f"规则 {name} 缺字段 {missing}")

    def test_production_rules_are_gated(self):
        for name in ("put_v5", "call_v5"):
            self.assertIn("高波期", sample.RULES[name].get("exclude_regimes", ()),
                          f"{name} 是生产规则，必须带高波期闸门")

    def test_research_baselines_not_gated(self):
        # put_raw / put_all 是研究基线，故意不加闸门（用来度量区制效应）
        for name in ("put_raw", "put_all"):
            self.assertFalse(sample.RULES[name].get("exclude_regimes"),
                             f"{name} 是研究基线，不应带闸门")

    def test_unknown_rule_raises(self):
        with self.assertRaises(KeyError):
            sample.select(_panel(), "not_a_rule")


class TestStatsConsistency(unittest.TestCase):
    """点估计与区间必须同源（本项目反复强调的第一条硬约束）。"""

    @staticmethod
    def _days():
        return pd.DataFrame({
            "date": [1, 2, 3, 4],
            "win": [2.0, 2.0, 2.0, 2.0],
            "lose": [-1.0, -1.0, -1.0, -1.0],
            "hit": [0.5, 0.5, 0.5, 0.5],
            "n": [10, 10, 10, 10],
            "mret": [0.5, 0.5, 0.5, 0.5],
            "med": [0.0, 0.0, 0.0, 0.0],
        })

    def test_pstar_derived_from_same_R(self):
        s = st.summarize(self._days())
        self.assertAlmostEqual(s["R"], 2.0, places=6)
        self.assertAlmostEqual(s["pstar"], 1 / (1 + s["R"]) * 100, places=6)

    def test_empty_days_returns_empty(self):
        self.assertEqual(st.summarize(pd.DataFrame()), {})


class TestScreenPureFunctions(unittest.TestCase):
    """screen 里的展示逻辑，不依赖面板。"""

    def test_verdict_put(self):
        self.assertEqual(verdict("认沽", -0.20), "✓")
        self.assertTrue(verdict("认沽", -0.50).startswith("✗"))

    def test_verdict_call_always_rejected(self):
        self.assertEqual(verdict("认购", 0.20), "✗认购无规则")

    def test_verdict_nan(self):
        self.assertEqual(verdict("认沽", np.nan), "—")

    def test_tags(self):
        tags = tags_of(dte=30, vwap=0.12, r2=0.30, delta=-0.20)
        self.assertIn("期限优", tags)
        self.assertIn("成本可", tags)
        self.assertNotIn("R²低", tags)
        self.assertIn("R²低", tags_of(dte=30, vwap=0.12, r2=0.10, delta=-0.2))
        self.assertIn("成本差", tags_of(dte=300, vwap=0.02, r2=0.5, delta=-0.05))


class TestPerfTables(unittest.TestCase):
    """展示用硬编码表的结构约束（数值一致性由 studies perf 校验）。"""

    def test_layers_length(self):
        self.assertEqual(len(sample.LAYERS), 4)

    def test_layers_deltas_monotone(self):
        rs = [x[1] for x in sample.LAYERS]
        self.assertEqual(rs, sorted(rs), "逐层贡献应单调不降")

    def test_perf_keys(self):
        need = {"R", "R_lo", "p_be", "mret", "hit", "n_obs", "n_bet", "blocks"}
        for name in ("put_v5", "put_two", "call_v5"):
            self.assertTrue(need <= set(sample.PERF[name]),
                            f"{name} 的 PERF 缺字段")


class TestQualityOrder(unittest.TestCase):
    """展示排序：先「波动可预测」（r2 >= R2_MIN），组内按 gap 降序。

    2026-12-07 之前只按 gap 排，把「便宜但不可测」和「便宜且可测」
    混在一起——实测 r2<0.10 组 R=1.77 vs r2>=0.10 组 4.65。
    """

    @staticmethod
    def _df():
        return pd.DataFrame({
            "code": ["a", "b", "c", "d"],
            "gap": [20.0, 10.0, 15.0, 5.0],
            "r2": [0.05, 0.30, 0.08, 0.20],   # a/c 不合格，b/d 合格
        })

    def test_qualified_group_first(self):
        out = sample.quality_order(self._df())
        self.assertEqual(list(out.code), ["b", "d", "a", "c"],
                         "合格组（r2>=0.1）应先出现，组内按 gap 降序")

    def test_missing_r2_falls_back_to_gap(self):
        d = self._df().drop(columns=["r2"])
        out = sample.quality_order(d)
        self.assertEqual(list(out.code), ["a", "c", "b", "d"],
                         "没有 r2 列时退化为纯 gap 排序")

    def test_empty_input(self):
        self.assertEqual(len(sample.quality_order(pd.DataFrame())), 0)

    def test_r2_min_is_a_threshold_not_a_filter(self):
        # quality_order 只排序、不删行——过滤会让候选数量变化，
        # 那是规则变更，不该藏在展示层。
        d = self._df()
        self.assertEqual(len(sample.quality_order(d)), len(d))


if __name__ == "__main__":
    unittest.main()
