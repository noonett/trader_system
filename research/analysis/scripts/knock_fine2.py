import math,numpy as np
rng=np.random.default_rng(22)
def knock_dn(S,buf,sig,days,steps,n=200000):
    nst=days*steps; dt=1/(252*steps)
    z=rng.standard_normal((n,nst))
    lr=(-0.5*sig*sig)*dt+sig*math.sqrt(dt)*z
    p=S*np.exp(np.cumsum(lr,axis=1))
    return float((p.min(axis=1)<=S*(1-buf)).mean())
for lab,buf in [("67283 收回45",0.1412),("67085 收回44",0.1603),("63552 收回45.8",0.1260),("67834 收回48.8",0.0687)]:
    d1=knock_dn(52.40,buf,0.379,20,1)*100; d26=knock_dn(52.40,buf,0.379,20,26)*100
    print("%s: 日频 %.1f%% -> 盘中(10分钟) %.1f%%" % (lab,d1,d26))
