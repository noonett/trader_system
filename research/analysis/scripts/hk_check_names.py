import pandas as pd, numpy as np
for code,lab in [("6869","长飞光纤"),("2513","智谱"),("9992","泡泡玛特"),("3690","美团"),("9961","携程"),("2269","药明生物")]:
    try:
        import json,urllib.request
        UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
        u=f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=hk{code},day,,,300,qfq"
        j=json.loads(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=25).read().decode())
        d=j["data"]["hk"+code]; k=d.get("qfqday") or d.get("day")
        a=pd.DataFrame([r[:6] for r in k],columns=["date","open","close","high","low","volume"])
        for c in ("open","close","high","low","volume"): a[c]=a[c].astype(float)
        c=a.close.values
        jumps=[(a.date.iloc[i],c[i-1],c[i]) for i in range(1,len(c)) if abs(c[i]/c[i-1]-1)>0.25]
        print("%s %s: n=%d 近5日 %s | 单日>25%%跳变 %d 次" % (code,lab,len(c),np.round((c[-1]/c[-6:-1]-1)*100,1),len(jumps)))
        print("   最近5日: " + " | ".join("%s %.2f(%+.1f%%)"%(str(a.date.iloc[i])[:10],a.close.iloc[i],(a.close.iloc[i]/a.close.iloc[i-1]-1)*100) for i in range(len(a)-5,len(a))))
    except Exception as e:
        print(code,lab,"ERR",str(e)[:40])