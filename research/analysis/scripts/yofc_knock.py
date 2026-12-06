import math,numpy as np
rng=np.random.default_rng(77)
S=124.0; sig=0.979
def kn_dn(S,buf,sig,days,steps=26,n=200000):
    nst=days*steps; dt=1/(252*steps)
    z=rng.standard_normal((n,nst)); lr=(-0.5*sig*sig)*dt+sig*math.sqrt(dt)*z
    p=S*np.exp(np.cumsum(lr,axis=1))
    return float((p.min(axis=1)<=S*(1-buf)).mean())
for lvl in (120,115,112,110,105,102,95,75):
    buf=(S-lvl)/S
    print("长飞牛证 收回%.0f: 缓冲%.1f%% 杠杆≈%.1fx | 20日收回概率 %.1f%%" % (lvl,buf*100,S/(S-lvl),kn_dn(S,buf,sig,20)*100))
