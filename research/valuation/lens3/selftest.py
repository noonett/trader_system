# -*- coding: utf-8 -*-
"""lens3 自检：验证架构约束是否真的生效。"""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lens3.core as C  # noqa: E402

ok, fail = 0, 0


def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"  PASS  {name}")
    else:
        fail += 1
        print(f"  FAIL  {name}  {detail}")


print("=" * 66)
print("1) L2 必须拒绝主观词")
print("=" * 66)
try:
    C.Metric("X", "pe", 10.0, "这只股票被高估")
    check("拒绝『高估』", False, "未抛异常")
except ValueError:
    check("拒绝『高估』", True)
try:
    C.Metric("X", "pe", 10.0, "建议买入")
    check("拒绝『建议』", False, "未抛异常")
except ValueError:
    check("拒绝『建议』", True)
m = C.Metric("X", "pe", 10.0, "S0 / eps_ttm")
check("正常公式可通过", m.value == 10.0)

print()
print("=" * 66)
print("2) L3 View 默认值与符号")
print("=" * 66)
v_up = C.View("X", "up", 10, 60, "R1", 0.3)
v_dn = C.View("X", "down", 10, 60, "R2", 0.3)
check("up 符号为正", v_up.signed_move() == 10)
check("down 符号为负", v_dn.signed_move() == -10)
check("view_id 自动生成", len(v_up.view_id) == 12)
check("默认 open", v_up.status == "open")

print()
print("=" * 66)
print("3) 做空正股的亏损必须标为无上限")
print("=" * 66)
r_short = C.payoff_stock(v_dn)
r_long = C.payoff_stock(v_up)
check("做空 max_loss 为 None", r_short["max_loss_pct"] is None,
      f"got {r_short['max_loss_pct']}")
check("买入 max_loss 为 -100", r_long["max_loss_pct"] == -100.0)
check("做空有说明", "无上限" in r_short["max_loss_note"])

print()
print("=" * 66)
print("4) 权证定价自洽性：内在价值 vs BS")
print("=" * 66)
# 深度价内看跌：BS 应接近内在价值
pv = C.bs(50, 80, 1 / 365, 0.3, call=False)
check("深度价内≈内在价值", abs(pv - 30) < 0.5, f"bs={pv:.3f}")
# 到期日为 0 时退化为内在价值
check("T=0 退化为内在价值",
      abs(C.bs(50, 80, 0, 0.3, call=False) - 30) < 1e-9)
# put-call parity
S0, K, T, sig = 100, 100, 0.5, 0.3
c = C.bs(S0, K, T, sig, call=True)
p = C.bs(S0, K, T, sig, call=False)
import math
parity = c - p - (S0 * math.exp(-0.01 * T) - K * math.exp(-0.04 * T))
check("put-call parity", abs(parity) < 1e-9, f"err={parity:.2e}")

print()
print("=" * 66)
print("5) Delta 边界")
print("=" * 66)
check("深度价内 put |delta|→1",
      abs(C.delta(30, 100, 0.01, 0.3, call=False)) > 0.99)
check("深度价外 put |delta|→0",
      abs(C.delta(200, 100, 0.01, 0.3, call=False)) < 0.01)
check("Delta 单调（spot 越低 put delta 越大）",
      abs(C.delta(90, 100, 0.5, 0.3, call=False)) >
      abs(C.delta(110, 100, 0.5, 0.3, call=False)))

print()
print("=" * 66)
print("6) Ledger 持久化与打分")
print("=" * 66)
with tempfile.TemporaryDirectory() as td:
    p = os.path.join(td, "sub", "led.json")
    L = C.Ledger(p)
    check("自动建目录", os.path.isdir(os.path.join(td, "sub")))
    vid = L.add(v_dn)
    check("写入一条", len(L.rows) == 1)
    L2 = C.Ledger(p)
    check("重新加载", len(L2.rows) == 1 and L2.rows[0]["view_id"] == vid)
    out = L2.score(vid, -5.0)
    check("看跌且跌 → 命中", out["hit"] is True)
    vid2 = L2.add(v_up)
    out2 = L2.score(vid2, -5.0)
    check("看涨但跌 → 未命中", out2["hit"] is False)
    st = L2.stats()
    check("统计命中率 0.5", st["hit_rate"] == 0.5, f"got {st}")
    check("无 open 残留", st["open"] == 0)

print()
print("=" * 66)
print(f"结果：{ok} 通过 / {fail} 失败")
print("=" * 66)
sys.exit(0 if fail == 0 else 1)
