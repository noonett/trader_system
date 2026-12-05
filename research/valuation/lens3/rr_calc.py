# -*- coding: utf-8 -*-
"""盈亏比测算：区分「带止损」与「持有到归零」两种口径。"""
import math

R, Q = 0.04, 0.01


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def analyze(name, S0, K, ratio, mid, iv, dte, call, stop_px):
    T = dte / 365.0
    be = (K + mid * ratio) if call else (K - mid * ratio)
    need = (be / S0 - 1) * 100
    d2 = (math.log(S0 / be) + (R - Q - 0.5 * iv ** 2) * T) / (iv * math.sqrt(T))
    p_be = ncdf(d2) if call else ncdf(-d2)

    ST = S0 * (1.10 if call else 0.90)
    intr = max(ST - K, 0) if call else max(K - ST, 0)
    ret = (intr / ratio / mid - 1) * 100
    stop = (stop_px / mid - 1) * 100

    print(f"{name}")
    print(f"   现价 {S0:.2f} | 行权 {K:.2f} | 权利金 {mid} | 剩 {dte} 天")
    print(f"   保本点 {be:.2f}（需{'涨' if call else '跌'}{abs(need):.2f}%）"
          f"  保本概率 {p_be*100:.1f}%")
    print(f"   有利 10% 收益 {ret:+.0f}%   止损位 {stop:+.0f}%")
    print(f"   盈亏比（带止损）= {abs(ret/stop):.1f} : 1")
    print(f"   盈亏比（归零）  = {abs(ret/100):.2f} : 1")
    p = 0.5
    print(f"   [参考] 若胜率 50%：带止损期望 "
          f"{(0.5*ret + 0.5*stop):+.0f}%；归零期望 {(0.5*ret - 0.5*100):+.0f}%")
    print()
    return dict(name=name, ret=ret, stop=stop, p_be=p_be * 100,
                rr_stop=abs(ret / stop), rr_zero=abs(ret / 100))


print("=" * 62)
a = analyze("14444 腾讯国君七一沽A", 334.40, 338.88, 100, 0.127, 0.277, 31, False, 0.080)
b = analyze("14545 腾讯法巴七一沽A", 334.40, 340.00, 100, 0.140, 0.294, 31, False, 0.088)
c = analyze("14448 小米国君七一购A", 24.02, 24.68, 10, 0.099, 0.448, 31, True, 0.060)

print("=" * 62)
print("排序（按带止损盈亏比）")
for x in sorted([a, b, c], key=lambda z: -z["rr_stop"]):
    print(f"  {x['name']:24s} {x['rr_stop']:4.1f} : 1   "
          f"（保本概率 {x['p_be']:.0f}%，目标 {x['ret']:+.0f}%）")
