import math, numpy as np
def hit_analytic(S,B,sigma,T,mu=0.0):
    b=math.log(B/S)
    return (0.5*(1+math.erf((b-mu*T)/(sigma*math.sqrt(T)))) +
            math.exp(2*mu*b/(sigma*sigma))*(0.5*(1+math.erf((b+mu*T)/(sigma*math.sqrt(T))))))
def hit_mc(S,B,sigma,Tdays,mu=0.0,n=200000,seed=7):
    rng=np.random.default_rng(seed)
    dt=1/252; nst=Tdays
    z=rng.standard_normal((n,nst))
    lr=(mu-0.5*sigma*sigma)*dt + sigma*math.sqrt(dt)*z
    path=np.exp(np.cumsum(lr,axis=1))
    mn=path.min(axis=1)
    return float((mn <= B/S).mean())
print("校验 (华虹 σ=56.6%)：10% 缓冲")
for d in (5,10,20,40):
    a=hit_analytic(74.95,74.95*0.9,0.566,d/252)
    m=hit_mc(74.95,74.95*0.9,0.566,d)
    print("  %2dd: 解析 %.1f%% | 蒙特卡洛(日频) %.1f%%" % (d,a*100,m*100))
print("\n=== 修正后的收回概率表（日频蒙特卡洛，零漂移，σ=HV20）===")
for name,S,hv in [("华虹1347",74.95,0.566),("中芯0981",52.40,0.379),("中兴0763",19.47,0.294)]:
    print("\n%s S=%.2f σ=%.1f%%" % (name,S,hv*100))
    print("  缓冲\\天数     5d      10d      20d      40d")
    for buf in (0.05,0.10,0.15,0.20,0.25):
        vals=[hit_mc(S,S*(1-buf),hv,d,n=100000) for d in (5,10,20,40)]
        print("   %3.0f%%      %s" % (buf*100,"  ".join("%5.1f%%"%(v*100) for v in vals)))