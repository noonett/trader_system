import numpy as np, math
rng=np.random.default_rng(42)
def first_touch(S0, up, dn, sig, days, n=200000, steps=26):
    """返回 +1=先触上障, -1=先触下障, 0=都没触"""
    nst=days*steps; dt=1/(252*steps)
    z=rng.standard_normal((n,nst))
    lr=(-0.5*sig*sig)*dt+sig*math.sqrt(dt)*z
    p=S0*np.exp(np.cumsum(lr,axis=1))
    hit_up=(p>=up).cumsum(axis=1)>0
    hit_dn=(p<=dn).cumsum(axis=1)>0
    first_up=np.where(hit_up.any(axis=1), hit_up.argmax(axis=1), 10**9)
    first_dn=np.where(hit_dn.any(axis=1), hit_dn.argmax(axis=1), 10**9)
    return float((first_up<first_dn).mean())
cases=[
 ("票1 华虹熊证 68265", 74.95, 80.0, 70.0, 0.566, 20, -21.6, +43.8),
 ("票2 中芯牛证 67283", 52.40, 58.0, 48.0, 0.379, 20, -59.1, +54.5),
 ("票2b 中芯正股",      52.40, 58.0, 48.0, 0.379, 20, -8.4,  +10.7),
 ("票1b 华虹认沽 25502",74.95, 80.0, 70.0, 0.566, 20, -40.4, +19.5),
 ("中芯认沽 28902",     52.40, 56.0, 48.0, 0.379, 20, -50.3, +49.1),
 ("票1c 华虹熊证 目标65",74.95, 80.0, 65.0, 0.566, 20, -21.6, +76.5),
 ("票2c 中芯牛证 目标63.3",52.40, 58.0, 45.0+0.01, 0.379, 20, -59.0, +114.8),
]
print("%-24s 先触目标概率  盈亏比   期望(占权利金)" % "候选")
for name,S0,up,dn,sig,days,loss,gain in cases:
    p=first_touch(S0,up,dn,sig,days)
    rr=gain/abs(loss)
    ev=p*gain-(1-p)*abs(loss)
    print("%-24s   %5.1f%%      %5.2f:1   %+7.1f%%" % (name,p*100,rr,ev))
