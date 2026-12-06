import glob, os, math
import numpy as np, pandas as pd

D = "research/data/hk/options"
TODAY = pd.Timestamp("2026-10-16")
INFO = {"HOS":("华虹宏力 01347",74.95,0.621,0.566,0.731),
        "ZTE":("中兴通讯 00763",19.47,0.309,0.294,0.291),
        "SMC":("中芯国际 00981",52.40,0.427,0.379,0.464)}
R = 0.032

def bs_price(S,K,T,v,typ,r=R):
    if T<=0 or v<=0: return max(0,(S-K) if typ=="call" else (K-S))
    d1=(math.log(S/K)+(r+0.5*v*v)*T)/(v*math.sqrt(T)); d2=d1-v*math.sqrt(T)
    if typ=="call": return S*0.5*(1+math.erf(d1/math.sqrt(2)))-K*math.exp(-r*T)*0.5*(1+math.erf(d2/math.sqrt(2)))
    return K*math.exp(-r*T)*0.5*(1+math.erf(-d2/math.sqrt(2)))-S*0.5*(1+math.erf(-d1/math.sqrt(2)))

def barrier_hit(S,B,sigma,T,mu=0.0):
    """P(触及 B)，GBM，B<S"""
    b=math.log(B/S)
    return (0.5*(1+math.erf((b-mu*T)/(sigma*math.sqrt(T)))) +
            math.exp(2*mu*b/(sigma*sigma)) * 0.5*(1+math.erf((b+mu*T)/(sigma*math.sqrt(T)))))

print("="*90)
print("PART 1  期权链结构 (HKEX EOD 2026-10-16)")
for cls,(label,spot,hv10,hv20,hv60) in INFO.items():
    fs=glob.glob(os.path.join(D,f"hkex_{cls}_*.csv"))
    df=pd.read_csv(fs[0])
    df["days"]=(pd.to_datetime(df.expiry)-TODAY).dt.days
    df=df[df.days>=3]          # 剔除当日到期
    print(f"\n### {cls} {label} S={spot}  HV10={hv10*100:.0f}% HV20={hv20*100:.0f}% HV60={hv60*100:.0f}%")
    rows=[]
    for e in sorted(df.expiry.unique()):
        sub=df[df.expiry==e]; T=sub.days.iloc[0]/365
        c=sub[sub.type=="call"].set_index("strike"); p=sub[sub.type=="put"].set_index("strike")
        def iv(k):
            v=[]
            if k in c.index and not pd.isna(c.loc[k,"iv"]): v.append(c.loc[k,"iv"])
            if k in p.index and not pd.isna(p.loc[k,"iv"]): v.append(p.loc[k,"iv"])
            return float(np.mean(v)) if v else np.nan
        ks=sorted(set(c.index)|set(p.index))
        lo=[k for k in ks if k<=spot and not pd.isna(iv(k))]; hi=[k for k in ks if k>=spot and not pd.isna(iv(k))]
        atm=np.nan
        if lo and hi:
            k1,k2=max(lo),min(hi); atm=iv(k1) if k1==k2 else iv(k1)+(iv(k2)-iv(k1))*(spot-k1)/(k2-k1)
        coi=c["oi"].fillna(0).sum(); poi=p["oi"].fillna(0).sum()
        cv=c["volume"].fillna(0).sum(); pv=p["volume"].fillna(0).sum()
        rows.append([e,sub.days.iloc[0],atm,coi,poi,(poi/coi if coi else np.nan),cv,pv])
    t=pd.DataFrame(rows,columns=["expiry","days","ATM_IV%","callOI","putOI","P/C","callVol","putVol"])
    print(t.to_string(index=False,float_format=lambda x:f"{x:,.1f}"))

    # 最近月 ATM 期权成本 / 盈亏平衡
    e1=t.expiry.iloc[0]; d1=t.days.iloc[0]; iv1=t["ATM_IV%"].iloc[0]/100
    Tc=d1/365
    call=bs_price(spot,spot,Tc,iv1,"call"); put=bs_price(spot,spot,Tc,iv1,"put")
    print(f"  近月 {e1}({d1}d) ATM IV={iv1*100:.1f}%: ATM call≈{call:.3f} ({call/spot*100:.1f}% of S), "
          f"ATM put≈{put:.3f} ({put/spot*100:.1f}%), straddle≈{(call+put)/spot*100:.1f}%")
    print(f"  → 买入 ATM call 需涨 {call/spot*100:.1f}% 才回本(静态,忽略Delta路径)；相对 HV20={hv20*100:.0f}% "
          f"IV/HV20={iv1/hv20:.2f}")

    # 大额 OI 明细（近月 + 第3个月）
    for e in [t.expiry.iloc[0], t.expiry.iloc[min(2,len(t)-1)]]:
        sub=df[df.expiry==e]
        by=sub.groupby(["strike","type"])["oi"].sum().unstack(fill_value=0)
        by["tot"]=by.sum(axis=1)
        top=by.sort_values("tot",ascending=False).head(5)
        print(f"  {e} OI TOP5: " + " | ".join(f"K{k:g}:C{int(r.get('call',0))}/P{int(r.get('put',0))}" for k,r in top.iterrows()))

print("\n"+"="*90)
print("PART 2  牛熊证收回概率 (GBM, 零漂移, 每只标的用 HV20)")
for name,spot,hv in [("华虹1347",74.95,0.566),("中芯0981",52.40,0.379),("中兴0763",19.47,0.294)]:
    print(f"\n{name} S={spot} σ(HV20)={hv*100:.1f}%")
    print("  缓冲\\天数   5d     10d     20d     40d")
    for buf in [0.05,0.10,0.15,0.20,0.25]:
        B=spot*(1-buf)
        vals=[barrier_hit(spot,B,hv,T/365) for T in (5,10,20,40)]
        print(f"   {buf*100:>3.0f}%     " + "  ".join(f"{v*100:5.1f}%" for v in vals))

print("\n"+"="*90)
print("PART 3  A/H 溢价粗算 (H 折人民币, FX 假设见报告)")
for nm,a,h,fx in [("华虹",166.63,74.95,0.912),("中芯",99.70,52.40,0.912),("中兴",27.27,19.47,0.912)]:
    hp=h*fx
    print(f"  {nm}: A={a} CNY, H={hp:.1f} CNY({h:.2f} HKD) → A/H 溢价 {(a/hp-1)*100:+.1f}%  (H 折价 {(1-hp/a)*100:.1f}%)")