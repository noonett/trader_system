import math,numpy as np
rng=np.random.default_rng(9)
def path(S,sig,days,n=200000):
    z=rng.standard_normal((n,days)); lr=(-0.5*sig*sig)/252+sig*math.sqrt(1/252)*z
    return S*np.exp(np.cumsum(lr,axis=1))
def up(S,buf,sig,days,n=200000): return float((path(S,sig,days,n).max(axis=1)>=S*(1+buf)).mean())
def dn(S,buf,sig,days,n=200000): return float((path(S,sig,days,n).min(axis=1)<=S*(1-buf)).mean())
for lab,f,S,b,sig in [("68265 华虹熊 收回90",up,74.95,0.2008,0.566),("68384 华虹熊 收回95",up,74.95,0.2675,0.566),
                      ("67283 中芯牛 收回45",dn,52.40,0.1412,0.379),("67085 中芯牛 收回44",dn,52.40,0.1603,0.379),
                      ("67834 中芯牛 收回48.8",dn,52.40,0.0687,0.379),("66976 中芯熊 收回61.8",up,52.40,0.1794,0.379)]:
    print(f"{lab}: 20d {f(S,b,sig,20)*100:.1f}% | 40d {f(S,b,sig,40)*100:.1f}%")
