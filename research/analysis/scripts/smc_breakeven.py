import math, numpy as np, pandas as pd
def N(x): return 0.5*(1+math.erf(x/math.sqrt(2)))
S=52.40; T=75/365; IV=0.40; HV=0.379; K=52.5; NST=52
cost=3.74; sp=2.40
rng=np.random.default_rng(3); n=300000
Z=rng.standard_normal((n,NST))
def paths(mu):
    lr=(mu-0.5*HV*HV)/252 + HV*math.sqrt(1/252)*Z
    return S*np.exp(np.cumsum(lr,axis=1))
def ev(mu, kind, fin):
    p=paths(mu); end=p[:,-1]; knocked=p.min(axis=1)<=47.16
    if kind=="call": r=np.maximum(end-52.5,0)/cost-1
    elif kind=="spread": r=np.minimum(np.maximum(end-52.5,0),7.5)/sp-1
    else: r=np.where(knocked,-1.0,(end-47.16)/5.24-1-fin)
    return r.mean()
def breakeven(kind,fin=0.0):
    lo,hi=-1.0,2.5
    for _ in range(60):
        mid=(lo+hi)/2
        if ev(mid,kind,fin)<0: lo=mid
        else: hi=mid
    return (lo+hi)/2
print("=== 打平所需年化漂移（中芯，75天，σ=HV 37.9%）===")
for kind,lab,fin in [("call","12月 52.5 认购（裸买）",0),("spread","52.5/60 认购价差",0),
                     ("cbbc","牛证 -10% 缓冲（融资 3.5%/年）",0.0072),
                     ("cbbc","牛证 -10% 缓冲（融资 6.5%/年）",0.0134)]:
    be=breakeven(kind,fin)
    print("  %-28s 打平需 %+6.1f%%/年（区间 %+.1f%%）" % (lab,(math.exp(be/T)-1)*100,(math.exp(be)-1)*100))

print("\n=== 各漂移下的期望收益（占投入资本）===")
print("  年化漂移    认购      价差      牛证(3.5%)  牛证(6.5%)")
for mu in (0.0,0.15,0.30,0.50):
    print("  %+5.0f%%     %+7.1f%%  %+7.1f%%   %+8.1f%%   %+8.1f%%" % (mu*100,ev(mu,"call",0)*100,ev(mu,"spread",0)*100,ev(mu,"cbbc",0.0072)*100,ev(mu,"cbbc",0.0134)*100))

print("\n=== 历史基准率：中芯在“距60日高点回撤≥20%”之后 ===")
d=pd.read_csv("research/data/hk/kline_0981.csv"); d["date"]=pd.to_datetime(d["date"]); d=d.sort_values("date").reset_index(drop=True)
c=d.close.astype(float)
dd=c/c.rolling(60).max()-1
for fwd in (10,20,60):
    fr=c.shift(-fwd)/c-1
    m=dd<=-0.20
    x=fr[m].dropna()
    # 去重叠：每 20 个交易日只取一次
    idx=[i for i in range(len(d)) if m.iloc[i]]
    keep=[]; last=-99
    for i in idx:
        if i-last>=fwd: keep.append(i); last=i
    y=fr.iloc[keep].dropna()
    print("  未来%2d日: 全样本 n=%3d 均值 %+6.1f%% 中位 %+6.1f%% 胜率 %4.0f%% | 去重叠 n=%2d 均值 %+6.1f%% 胜率 %4.0f%%"
          % (fwd,len(x),x.mean()*100,x.median()*100,(x>0).mean()*100,len(y),y.mean()*100,(y>0).mean()*100))
print("  当前回撤: %.1f%%" % (dd.iloc[-1]*100))