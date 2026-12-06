import math, numpy as np
def N(x): return 0.5*(1+math.erf(x/math.sqrt(2)))
def bs(S,K,T,v,typ,mu=0.0):
    d1=(math.log(S/K)+(mu+0.5*v*v)*T)/(v*math.sqrt(T)); d2=d1-v*math.sqrt(T)
    if typ=="call": return S*math.exp(mu*T)*N(d1)-K*N(d2)
    return K*N(-d2)-S*math.exp(mu*T)*N(-d1)
def solve_mu(S,K,T,v,target):
    lo,hi=-1.5,3.0
    for _ in range(300):
        mid=(lo+hi)/2
        if bs(S,K,T,v,"call",mid) > target: hi=mid
        else: lo=mid
    return (lo+hi)/2

S=52.40; T=75/365; IV=0.40; HV=0.379; K=52.5; NST=52   # 75 日历日 ≈ 52 交易日
cost=bs(S,K,T,IV,"call"); fair=bs(S,K,T,HV,"call")
print("=== 中芯 12月 52.5 call（75天）===")
print("  价格 %.2f (%.2f%%S) | HV零漂移公允 %.2f (%.2f%%S) | 溢价 %+.1f%%" % (cost,cost/S*100,fair,fair/S*100,(cost/fair-1)*100))
print("  保本 %.2f (+%.1f%%) | 打平所需年化漂移 %+.0f%%" % (K+cost,(K+cost)/S*100-100,(math.exp(solve_mu(S,K,T,HV,cost)/T)-1)*100))
print("  初始Delta %.2f | 年化Theta约 %.0f%% of premium" % (N((math.log(S/K)+0.5*IV*IV*T)/(IV*math.sqrt(T))), (bs(S,K,T-1/365,IV,'call')-cost)/cost*36500/100))

print("\n=== 52.5/60 call 价差（宽 7.5）===")
c1=bs(S,52.5,T,IV,"call"); c2=bs(S,60,T,IV,"call"); sp=c1-c2
f1=bs(S,52.5,T,HV,"call"); f2=bs(S,60,T,HV,"call")
print("  成本 %.2f (%.2f%%S) | 最大收益 %.2f | 盈亏比 %.2f:1 | 保本 %.2f (+%.1f%%) | 溢价 %+.1f%%"
      % (sp,sp/S*100,7.5-sp,(7.5-sp)/sp,52.5+sp,(52.5+sp)/S*100-100,(sp/(f1-f2)-1)*100))

print("\n=== 蒙特卡洛（52 交易日，σ=HV 37.9%，牛证收回价 47.16=-10%%）===")
rng=np.random.default_rng(11); n=200000
def sim(mu, fin=0.072):
    z=rng.standard_normal((n,NST))
    lr=(mu-0.5*HV*HV)/252 + HV*math.sqrt(1/252)*z
    path=S*np.exp(np.cumsum(lr,axis=1)); end=path[:,-1]; mn=path.min(axis=1)
    knocked=mn<=47.16
    cbbc=np.where(knocked,-1.0,(end-47.16)/5.24-1-fin)
    call=np.maximum(end-52.5,0)/cost-1
    return knocked.mean(),cbbc.mean(),call.mean(),end.mean()/S-1,(cbbc>0).mean(),(call>0).mean()
print("  年化漂移  收回率  牛证E[R]  认购E[R]  正股E[R]  牛证胜率 认购胜率")
for mu in (-0.30,0.0,0.15,0.30,0.50,0.80):
    k,c,cl,st,w1,w2=sim(mu)
    print("  %+6.0f%%   %5.1f%%  %+7.1f%%  %+7.1f%%  %+6.1f%%   %5.1f%%   %5.1f%%" % (mu*100,k*100,c*100,cl*100,st*100,w1*100,w2*100))
print("\n  （牛证含 7.2%/期 融资成本；若不计融资，各行 +7.2pp）")