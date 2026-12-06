import numpy as np
rng=np.random.default_rng(101)
def p_down_first(S0, up, dn, sig, days, n=300000, steps=26, mu=0.0):
    nst=days*steps; dt=1/(252*steps)
    z=rng.standard_normal((n,nst))
    lr=(mu-0.5*sig*sig)*dt+sig*np.sqrt(dt)*z
    p=S0*np.exp(np.cumsum(lr,axis=1))
    hu=(p>=up); hd=(p<=dn)
    fu=np.where(hu.any(axis=1), hu.argmax(axis=1), 10**9)
    fd=np.where(hd.any(axis=1), hd.argmax(axis=1), 10**9)
    return float((fd<fu).mean())
cases=[
 ("68265 熊证 目标70/止损80", 74.95, 80.0, 70.0, 0.566, 20, +43.8, -21.6),
 ("68265 熊证 目标65/止损80", 74.95, 80.0, 65.0, 0.566, 20, +76.5, -21.6),
 ("68265 熊证 目标70/止损78.5",74.95,78.5, 70.0, 0.566, 20, +43.8, -11.8),
 ("67283 牛证 目标58/止损48", 52.40, 58.0, 48.0, 0.379, 20, +54.5, -59.1),
 ("67283 牛证 目标63.3/止损48",52.40,63.3, 48.0, 0.379, 20, +114.8, -59.1),
 ("中芯正股 目标58/止损48",   52.40, 58.0, 48.0, 0.379, 20, +10.7, -8.4),
 ("25502 认沽 目标70/止损80", 74.95, 80.0, 70.0, 0.566, 20, +19.5, -40.4),
 ("28902 认沽 目标48/止损56", 52.40, 56.0, 48.0, 0.379, 20, +49.1, -50.3),
]
print("%-28s 目标先触  盈亏比   期望" % "候选")
for name,S0,up,dn,sig,days,gain,loss in cases:
    p=p_down_first(S0,up,dn,sig,days)
    rr=gain/abs(loss)
    ev=p*gain-(1-p)*abs(loss)
    print("%-28s %5.1f%%   %5.2f:1  %+7.1f%%" % (name,p*100,rr,ev))
print()
print("（零漂移假设；华虹 σ=56.6%，中芯 σ=37.9%；20 交易日）")
