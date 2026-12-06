import numpy as np, pandas as pd
for name,lab in [("0981","中芯"),("1347","华虹")]:
    d=pd.read_csv(f"research/data/hk/kline_{name}.csv"); d["date"]=pd.to_datetime(d["date"]); d=d.sort_values("date").reset_index(drop=True)
    c=d.close.astype(float); dd=c/c.rolling(60).max()-1
    print("\n=== %s: 回撤≥20%% 后的前瞻收益（去重叠）===" % lab)
    for fwd in (20,60):
        fr=c.shift(-fwd)/c-1
        m=(dd<=-0.20)
        idx=[i for i in range(len(d)) if m.iloc[i]]
        keep=[]; last=-99
        for i in idx:
            if i-last>=fwd: keep.append(i); last=i
        sub=pd.DataFrame({"date":d.date.iloc[keep],"ret":fr.iloc[keep]}).dropna()
        for a,b in [("2024-01-01","2024-12-31"),("2025-01-01","2025-12-31"),("2026-01-01","2026-12-31")]:
            s=sub[(sub.date>=a)&(sub.date<=b)]
            if len(s): print("   %2d日 | %s: n=%2d 均值 %+7.1f%% 胜率 %3.0f%%" % (fwd,a[:4],len(s),s.ret.mean()*100,(s.ret>0).mean()*100))
        print("   %2d日 | 全期: n=%2d 均值 %+7.1f%% 中位 %+6.1f%% 胜率 %3.0f%%" % (fwd,len(sub),sub.ret.mean()*100,sub.ret.median()*100,(sub.ret>0).mean()*100))