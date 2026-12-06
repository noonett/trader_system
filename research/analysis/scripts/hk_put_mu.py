import math
def N(x): return 0.5*(1+math.erf(x/math.sqrt(2)))
def put_exp(S,K,T,v,mu):
    d1=(math.log(S/K)+(mu+0.5*v*v)*T)/(v*math.sqrt(T)); d2=d1-v*math.sqrt(T)
    return K*N(-d2)-S*math.exp(mu*T)*N(-d1)
def bs_put(S,K,T,v): return put_exp(S,K,T,v,0.0)
def solve_mu(S,K,T,v,cost):
    lo,hi=-5.0,1.0
    for _ in range(200):
        mid=(lo+hi)/2
        if put_exp(S,K,T,v,mid) > cost: lo=mid
        else: hi=mid
    return (lo+hi)/2
def table(tag,S,T,iv,hv,ks):
    print("\n%s S=%.2f T=%dd IV=%.0f%% HV=%.0f%%" % (tag,S,round(T*365),iv*100,hv*100))
    print("  行权价  成本%%S   保本需跌%%   打平所需年化漂移   初始Delta")
    for k in ks:
        c=bs_put(S,k,T,iv); be=k-c; mu=solve_mu(S,k,T,hv,c)
        ann=(math.exp(mu/T)-1)*100
        d1=(math.log(S/k)+(0.5*hv*hv)*T)/(hv*math.sqrt(T))
        print("  %6.1f  %6.2f%%   %6.1f%%      %+7.0f%%/年        %+.2f" % (k,c/S*100,(be/S-1)*100,ann,-N(-d1)))
table("华虹 12月(75d)",74.95,75/365,0.625,0.566,[75.0,70.0,67.5,60.0])
table("中芯 12月(75d)",52.40,75/365,0.400,0.379,[52.5,50.0,47.5,45.0])
table("华虹 10/29(13d)",74.95,13/365,0.60,0.566,[75.0,70.0])
print("\n情景：华虹反弹到 82.45 后（60天，IV 55%，HV 50%，W）")
table("华虹反弹后",82.45,60/365,0.55,0.50,[82.5,75.0,70.0])