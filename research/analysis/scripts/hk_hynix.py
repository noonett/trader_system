import json, re, urllib.request, numpy as np, pandas as pd
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
def get(url, ref=None):
    h={"User-Agent":UA}
    if ref: h["Referer"]=ref
    return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30).read().decode("utf-8","replace")

# --- SK Hynix ---
raw = get("https://api.finance.naver.com/siseJson.naver?symbol=000660&requestType=1&startTime=20251201&endTime=20261019&timeframe=day","https://finance.naver.com/")
raw2 = raw.replace("'",'"')
rows = json.loads(raw2)
hdr, data = rows[0], [r for r in rows[1:] if r and r[0] and str(r[0]).isdigit()]
df = pd.DataFrame(data, columns=["date","open","high","low","close","volume","frgn"])
df["close"]=df["close"].astype(float); df["high"]=df["high"].astype(float); df["low"]=df["low"].astype(float)
df["date"]=pd.to_datetime(df["date"], format="%Y%m%d")
df=df.sort_values("date").reset_index(drop=True)
c=df.close.values; r=np.diff(np.log(c))
print("SK Hynix 000660: n=%d  %s -> %s" % (len(df), df.date.iloc[0].date(), df.date.iloc[-1].date()))
print("  last close=%.0f  prev=%.0f  d1=%+.2f%%" % (c[-1], c[-2], (c[-1]/c[-2]-1)*100))
for n in (5,20,60,120):
    if len(c)>n: print("  ret%dd=%+.1f%%" % (n, (c[-1]/c[-1-n]-1)*100))
print("  DD from 52w high=%.1f%%  (high=%.0f)" % ((c[-1]/df.high.tail(252).max()-1)*100, df.high.tail(252).max()))
for n in (10,20,60):
    print("  HV%d=%.1f%%" % (n, np.std(r[-n:],ddof=1)*np.sqrt(252)*100))
print("  peak date=%s" % df.loc[df.high.idxmax(),"date"].date())

# --- FX via sina ---
for code in ("fx_susdhkd","fx_susdcny"):
    try:
        t=get("https://hq.sinajs.cn/list=%s"%code,"https://finance.sina.com.cn")
        print(code, "=>", t.strip()[:160])
    except Exception as e:
        print(code, "ERR", e)