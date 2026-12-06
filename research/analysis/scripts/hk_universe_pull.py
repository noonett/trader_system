import re, json, time, urllib.request, numpy as np, pandas as pd, os, sys
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
# 1) 从 HKEX 报告摘要解析 期权类别 -> 股票代码 + 名称
raw=open("research/data/hk/hkex_dqec_20261016.html","rb").read().decode("big5",errors="replace")
pat=re.compile(r"([A-Z0-9]{2,5})\s+(\S+?)\s*\((\d{5})\)\s+[\d,]+\s+[\d,]+\s+[\d,]+\s+[\d,]+\s+[\d,]+\s+[\d,]+")
seen={}
for m in pat.finditer(raw):
    cls,name,code=m.group(1),m.group(2),m.group(3)
    if code not in seen: seen[code]=(cls,name)
print("mapped stocks:",len(seen),flush=True)

def klines(code,n=700):
    u=f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=hk{code},day,,,{n},qfq"
    j=json.loads(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=25).read().decode())
    d=j["data"]["hk"+code]; k=d.get("qfqday") or d.get("day")
    return k

rows=[]; fail=0
os.makedirs("research/data/hk/univ",exist_ok=True)
for i,(code,(cls,name)) in enumerate(sorted(seen.items())):
    ok=False
    for att in range(3):
        try:
            k=klines(code)
            if not k or len(k)<150: break
            arr=pd.DataFrame([r[:6] for r in k],columns=["date","open","close","high","low","volume"])
            for c in ("open","close","high","low","volume"): arr[c]=arr[c].astype(float)
            arr["date"]=pd.to_datetime(arr["date"]); arr=arr.sort_values("date").reset_index(drop=True)
            c=arr.close.values
            if len(c)<150: break
            r=np.diff(np.log(c)); hv=lambda q: np.std(r[-q:],ddof=1)*np.sqrt(252)*100
            hi=arr.high.tail(252).max(); lo=arr.low.tail(252).min()
            tr=pd.concat([arr.high-arr.low,(arr.high-arr.close.shift()).abs(),(arr.low-arr.close.shift()).abs()],axis=1).max(axis=1)
            atr=tr.tail(14).mean()/c[-1]*100
            delta=np.diff(c); up=np.where(delta>0,delta,0); dn=np.where(delta<0,-delta,0)
            au=pd.Series(up).ewm(alpha=1/14,adjust=False).mean().iloc[-1]; ad=pd.Series(dn).ewm(alpha=1/14,adjust=False).mean().iloc[-1]
            rsi=100-100/(1+au/max(ad,1e-12))
            adt=(arr.volume*arr.close).tail(20).mean()/1e6
            ddser=pd.Series(c)/pd.Series(c).rolling(60).max()-1
            fr=pd.Series(c).shift(-20)/pd.Series(c)-1
            idx=[t for t in range(len(arr)) if ddser.iloc[t]<=-0.20]
            keep=[]; last=-99
            for t in idx:
                if t-last>=20: keep.append(t); last=t
            sub=pd.DataFrame({"date":arr.date.iloc[keep],"ret":fr.iloc[keep]}).dropna()
            s26=sub[sub.date>="2026-01-01"]
            rows.append(dict(code=code,cls=cls,name=name,close=c[-1],
                d5=(c[-1]/c[-6]-1)*100,d20=(c[-1]/c[-21]-1)*100,d60=(c[-1]/c[-61]-1)*100,
                dd=(c[-1]/hi-1)*100,offlow=(c[-1]/lo-1)*100,hv20=hv(20),hv60=hv(60),atr=atr,rsi=rsi,adt=adt,
                vsma20=(c[-1]/c[-20:].mean()-1)*100,
                n26=len(s26),base26=(s26.ret.mean()*100 if len(s26) else np.nan),
                win26=((s26.ret>0).mean()*100 if len(s26) else np.nan)))
            ok=True; break
        except Exception as e:
            time.sleep(1.0+att)
    if not ok: fail+=1
    if (i+1)%25==0: print("progress",i+1,"ok",len(rows),"fail",fail,flush=True)
    time.sleep(0.35)
df=pd.DataFrame(rows)
df.to_csv("research/data/hk/univ_screen_2026-10-16.csv",index=False)
print("DONE rows=",len(df),"fail=",fail)