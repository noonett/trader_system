import math
R=0.032
def bs(S,K,T,v,typ):
    if T<=0: return max(0,(S-K) if typ=="call" else (K-S))
    d1=(math.log(S/K)+(R+0.5*v*v)*T)/(v*math.sqrt(T)); d2=d1-v*math.sqrt(T)
    N=lambda x:0.5*(1+math.erf(x/math.sqrt(2)))
    return S*N(d1)-K*math.exp(-R*T)*N(d2) if typ=="call" else K*math.exp(-R*T)*N(-d2)-S*N(-d1)

def spread(name,S,iv,T,ks):
    print("\n%s  S=%.2f IV=%.1f%% T=%dd" % (name,S,iv*100,round(T*365)))
    for k1,k2 in ks:
        c1=bs(S,k1,T,iv,"call"); c2=bs(S,k2,T,iv,"call")
        cost=c1-c2; width=k2-k1
        print("  %g/%g call spread: 成本 %.2f (%.1f%% of S) | 最大收益 %.2f | 盈亏比 %.2f:1 | 保本 %.2f (+%.1f%%) | 到期最大收益 %.1f%%"
              % (k1,k2,cost,cost/S*100,width-cost,(width-cost)/cost,k1+cost,(k1+cost)/S*100-100,(width-cost)/cost*100))

spread("华虹 1347 12月(75d)",74.95,0.625,75/365,[(75,90),(75,85),(72.5,85)])
spread("中芯 0981 12月(75d)",52.40,0.40,75/365,[(52.5,60),(52.5,62.5),(55,65)])

print("\n=== 止损距离 vs ATR / 仓位 (目标: 单笔最大损失=总资金1%) ===")
for nm,S,atr,vol in [("华虹",74.95,7.3,0.566),("中芯",52.40,4.4,0.379),("中兴",19.47,2.9,0.294)]:
    for k in (2,3,4):
        stop=atr*k
        pos=1.0/stop*100
        print("  %s ATR=%.1f%%/日: %d×ATR 止损=%.0f%% → 1%%风险对应仓位 %.0f%% (上限20%%)" % (nm,atr,k,stop,min(pos,20)))