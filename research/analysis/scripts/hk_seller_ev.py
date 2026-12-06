import math
def N(x): return 0.5*(1+math.erf(x/math.sqrt(2)))
def bs(S,K,T,v,typ,r=0.0):
    if T<=0: return max(0,(K-S) if typ=="call" else (S-K))
    d1=(math.log(S/K)+(r+0.5*v*v)*T)/(v*math.sqrt(T)); d2=d1-v*math.sqrt(T)
    if typ=="call": return S*N(d1)-K*math.exp(-r*T)*N(d2)
    return K*math.exp(-r*T)*N(-d2)-S*N(-d1)
def prob_below(S,K,T,v,mu=0.0):
    d2=(math.log(S/K)+(mu-0.5*v*v)*T)/(v*math.sqrt(T))
    return N(-d2)

def seller(tag,S,T,iv,hv,structs):
    print("\n%s S=%.2f T=%dd IV=%.0f%% HV=%.0f%%" % (tag,S,round(T*365),iv*100,hv*100))
    print("  结构                       收入(%%S)   HV公允(%%S)  卖方edge(%%S)   最大损失(%%S)   HV口径胜率")
    for st in structs:
        kind=st[0]
        if kind=="put":
            k=st[1]; c=bs(S,k,T,iv,"put"); f=bs(S,k,T,hv,"put")
            print("  卖 %6.1f put（裸）          %6.2f%%     %6.2f%%      %+6.2f%%      %6.2f%%       %5.0f%%" % (k,c/S*100,f/S*100,(c-f)/S*100,(k-c)/S*100,prob_below(S,k,T,hv)*100))
        else:
            k1,k2=st[1],st[2]
            c=bs(S,k1,T,iv,"call")-bs(S,k2,T,iv,"call"); f=bs(S,k1,T,hv,"call")-bs(S,k2,T,hv,"call")
            maxloss=(k2-k1-c)
            print("  卖 %5.1f/%5.1f call 价差      %6.2f%%     %6.2f%%      %+6.2f%%      %6.2f%%       %5.0f%%" % (k1,k2,c/S*100,f/S*100,(c-f)/S*100,maxloss/S*100,prob_below(S,k1,T,hv)*100))

seller("华虹 12月",74.95,75/365,0.625,0.566,[("put",60.0),("callspread",90.0,110.0),("callspread",85.0,100.0)])
seller("中芯 12月",52.40,75/365,0.400,0.379,[("put",45.0),("callspread",62.5,75.0),("callspread",60.0,70.0)])
print("\n=== 跨式：市场 vs HV 公允 ===")
for tag,S,T,iv,hv in [("华虹13d",74.95,13/365,0.60,0.566),("华虹75d",74.95,75/365,0.625,0.566),("中芯13d",52.40,13/365,0.389,0.379),("中芯75d",52.40,75/365,0.40,0.379)]:
    mkt=bs(S,S,T,iv,"call")+bs(S,S,T,iv,"put"); fair=bs(S,S,T,hv,"call")+bs(S,S,T,hv,"put")
    print("  %s: 市场 %.1f%% | HV公允 %.1f%% | 差 %+.1fpp (%+.0f%% of 公允)" % (tag,mkt/S*100,fair/S*100,(mkt-fair)/S*100,(mkt/fair-1)*100))