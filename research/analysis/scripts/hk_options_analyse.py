import glob, os, math, re
import numpy as np, pandas as pd

D = "research/data/hk/options"
FILES = {"HOS":"华虹宏力 01347","ZTE":"中兴通讯 00763","SMC":"中芯国际 00981"}

def bs_delta(S, K, T, vol, r, typ):
    if vol is None or vol <= 0 or T <= 0: return np.nan
    d1 = (math.log(S/K) + (r + 0.5*vol*vol)*T) / (vol*math.sqrt(T))
    return math.exp(-r*T) * (0.5*(1+math.erf(d1/math.sqrt(2)))) if typ=="call" else -math.exp(-r*T)*(0.5*(1+math.erf(-d1/math.sqrt(2))))

def analyse(cls, label, df, spot, r=0.032):
    out = [f"\n### {cls} {label}  S={spot}"]
    exps = sorted(df.expiry.unique())
    # ---- per expiry ----
    recs = []
    for e in exps:
        sub = df[df.expiry==e]
        T = None
        d = pd.to_datetime(e)
        # 交易日 2026-10-16
        T = max((d - pd.Timestamp("2026-10-16")).days, 1) / 365.0
        calls = sub[sub.type=="call"].set_index("strike")
        puts  = sub[sub.type=="put"].set_index("strike")
        strikes = sorted(set(calls.index) | set(puts.index))
        # ATM IV: 用最接近平价的 OTM 期权(有IV的)线性插值
        def iv_at(K):
            cands = []
            if K in calls.index and not pd.isna(calls.loc[K,"iv"]): cands.append(float(calls.loc[K,"iv"]))
            if K in puts.index and not pd.isna(puts.loc[K,"iv"]): cands.append(float(puts.loc[K,"iv"]))
            return np.mean(cands) if cands else np.nan
        below = [k for k in strikes if k <= spot and not pd.isna(iv_at(k))]
        above = [k for k in strikes if k >= spot and not pd.isna(iv_at(k))]
        atm = np.nan
        if below and above:
            k1, k2 = max(below), min(above)
            v1, v2 = iv_at(k1), iv_at(k2)
            atm = v1 if k1==k2 else v1 + (v2-v1)*(spot-k1)/(k2-k1)
        elif below: atm = iv_at(max(below))
        elif above: atm = iv_at(min(above))
        # 固定 moneyness 的 skew
        def iv_mny(m):
            K = spot*m
            ks = sorted(strikes)
            if K <= ks[0] or K >= ks[-1]: return np.nan
            k1 = max([k for k in ks if k <= K]); k2 = min([k for k in ks if k >= K])
            v1, v2 = iv_at(k1), iv_at(k2)
            if pd.isna(v1) or pd.isna(v2): return np.nan
            return v1 if k1==k2 else v1 + (v2-v1)*(K-k1)/(k2-k1)
        iv90, iv100, iv110 = iv_mny(0.90), iv_mny(1.00), iv_mny(1.10)
        # 25-delta 近似
        deltas = []
        for K in strikes:
            for typ, src in (("call",calls),("put",puts)):
                if K in src.index and not pd.isna(src.loc[K,"iv"]):
                    dd = bs_delta(spot, K, T, float(src.loc[K,"iv"])/100, r, typ)
                    if not pd.isna(dd): deltas.append((abs(abs(dd)-0.25), typ, dd, float(src.loc[K,"iv"])))
        rr25 = np.nan
        if deltas:
            cd = sorted([x for x in deltas if x[1]=="call"], key=lambda x: x[0])
            pd_ = sorted([x for x in deltas if x[1]=="put"], key=lambda x: x[0])
            if cd and pd_:
                rr25 = cd[0][3] - pd_[0][3]
        coi = calls["oi"].fillna(0).sum(); poi = puts["oi"].fillna(0).sum()
        cvol = calls["volume"].fillna(0).sum(); pvol = puts["volume"].fillna(0).sum()
        recs.append(dict(expiry=e, days=(d-pd.Timestamp("2026-10-16")).days, atm_iv=atm, iv90=iv90, iv110=iv110, rr25=rr25,
                         call_oi=coi, put_oi=poi, pc_oi=(poi/coi if coi else np.nan), call_vol=cvol, put_vol=pvol))
    t = pd.DataFrame(recs)
    out.append(t.to_string(index=False, float_format=lambda x: f"{x:,.1f}"))
    # ---- walls for near expiries ----
    for e in exps[:3]:
        sub = df[df.expiry==e]
        by = sub.groupby(["strike","type"])["oi"].sum().unstack(fill_value=0)
        by["tot"] = by.sum(axis=1)
        top = by.sort_values("tot", ascending=False).head(6)
        near = by[(by.index > spot*0.8) & (by.index < spot*1.2)].sort_values("tot", ascending=False).head(5)
        out.append(f"-- {e} 全链OI前6 (K: call/put/total)")
        for k,row in top.iterrows(): out.append(f"   {k:>9.1f}: C={row.get('call',0):>7.0f} P={row.get('put',0):>7.0f} T={row['tot']:>7.0f}")
        out.append(f"-- {e} 现价±20%内 OI前5")
        for k,row in near.iterrows(): out.append(f"   {k:>9.1f}: C={row.get('call',0):>7.0f} P={row.get('put',0):>7.0f} T={row['tot']:>7.0f}")
        # max pain
        ks = sorted(by.index)
        best=None
        for P in ks:
            pay = sum(max(0,P-k)*row.get("call",0) + max(0,k-P)*row.get("put",0) for k,row in by.iterrows())
            if best is None or pay < best[1]: best=(P,pay)
        out.append(f"-- {e} Max Pain = {best[0]:.1f} ({(best[0]/spot-1)*100:+.1f}% vs spot)")
    # ---- 远价 OI 占比（"套牢/陈旧"仓位）----
    for e in exps[:1]:
        sub = df[df.expiry==e]
        tot = sub.oi.fillna(0).sum()
        far = sub[(sub.strike/spot>1.25)|(sub.strike/spot<0.75)].oi.fillna(0).sum()
        out.append(f"-- {e} |K/S-1|>25% 的 OI 占比 = {far/tot*100:.1f}% (总OI {tot:.0f})")
    return "\n".join(out)

for cls, label in FILES.items():
    fs = glob.glob(os.path.join(D, f"hkex_{cls}_*.csv"))
    if not fs: 
        print("missing", cls); continue
    df = pd.read_csv(fs[0])
    spot = {"HOS":74.95,"ZTE":19.47,"SMC":52.40}[cls]
    print(analyse(cls, label, df, spot))
    print("="*100)