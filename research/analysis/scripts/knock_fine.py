import math,numpy as np
rng=np.random.default_rng(21)
def knock_up(S,buf,sig,days,steps_per_day,n=200000):
    nst=days*steps_per_day; dt=1/(252*steps_per_day)
    z=rng.standard_normal((n,nst))
    lr=(-0.5*sig*sig)*dt+sig*math.sqrt(dt)*z
    p=S*np.exp(np.cumsum(lr,axis=1))
    return float((p.max(axis=1)>=S*(1+buf)).mean())
for steps in (1,4,26):
    print("68265 收回90 (+20.08%%) 20日 收回概率: 每日子步=%d -> %.1f%%" % (steps, knock_up(74.95,0.2008,0.566,20,steps)*100))
for steps in (1,4,26):
    print("68384 收回95 (+26.75%%) 20日: 子步=%d -> %.1f%%" % (steps, knock_up(74.95,0.2675,0.566,20,steps)*100))
