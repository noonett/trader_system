import math
def N(x): return 0.5*(1+math.erf(x/math.sqrt(2)))
def bs(S,K,T,v,typ="put",r=0.0):
    if T<=0 or v<=0: return max(0,(K-S) if typ=="put" else (S-K))
    d1=(math.log(S/K)+(r+0.5*v*v)*T)/(v*math.sqrt(T)); d2=d1-v*math.sqrt(T)
    if typ=="put": return K*math.exp(-r*T)*N(-d2)-S*N(-d1)
    return S*N(d1)-K*math.exp(-r*T)*N(d2)

def show(tag,S,T,iv,hv,ks):
    print("\n%s  S=%.2f T=%dd IV=%.0f%% HV=%.0f%%" % (tag,S,round(T*365),iv*100,hv*100))
    print("  结构                     成本(%%S)  保本价(需跌%%)   HV口径期望值(%%S)   EV/成本")
    for k in ks:
        cost=bs(S,k,T,iv); fair=bs(S,k,T,hv)
        be=k-cost
        ev=fair-cost
        print("  买入 %6.1f put（裸买）   %6.2f%%   %8.2f (%5.1f%%)   %+7.2f%%        %+.0f%%" % (k,cost/S*100,be,(be/S-1)*100,ev/S*100, ev/cost*100))
    for k1,k2 in [(ks[0], ks[-1])]:
        c=bs(S,k1,T,iv)-bs(S,k2,T,iv); f=bs(S,k1,T,hv)-bs(S,k2,T,hv)
        print("  熊市价差 %6.1f/%6.1f   %6.2f%%   最大收益 %5.2f%%   %+7.2f%%        %+.0f%%" % (k1,k2,c/S*100,(k2-k1-c)/S*100,(f-c)/S*100,(f-c)/c*100))

# 当前情形
show("华虹 1347 12月", 74.95, 75/365, 0.625, 0.566, [75.0, 67.5, 60.0])
show("华虹 1347 10/29(13天)", 74.95, 13/365, 0.60, 0.566, [75.0, 67.5, 60.0])
show("中芯 0981 12月", 52.40, 75/365, 0.400, 0.379, [52.5, 47.5, 45.0])

# 反弹后情形（假设反弹 10%，IV 压缩到 55%，HV 回落到 50%）
print("\n" + "="*80)
print("情景：华虹反弹 10% 到 82.4 之后再做空（假设 IV 55%、HV 50%，W）")
S=82.45; T=60/365; iv=0.55; hv=0.50
show("华虹反弹后 12月", S, T, iv, hv, [82.5, 75.0, 70.0])