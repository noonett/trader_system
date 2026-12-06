import os, glob
import numpy as np, pandas as pd

D = "research/data/hk"
files = sorted(glob.glob(os.path.join(D, "kline_*.csv")))
rows = []
for f in files:
    name = os.path.basename(f)[6:-4]
    df = pd.read_csv(f)
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").reset_index(drop=True)
    c = df["close"].astype(float).values
    if len(c) < 60: 
        rows.append({"name":name,"n":len(c)}); continue
    r = np.diff(np.log(c))
    def hv(n):
        return float(np.std(r[-n:], ddof=1) * np.sqrt(252) * 100) if len(r) >= n else np.nan
    hi252 = df["high"].astype(float).tail(252).max()
    lo252 = df["low"].astype(float).tail(252).min()
    ma20 = c[-20:].mean(); ma60 = c[-60:].mean()
    tr = pd.concat([df["high"]-df["low"], (df["high"]-df["close"].shift()).abs(), (df["low"]-df["close"].shift()).abs()], axis=1).max(axis=1)
    atr = tr.tail(14).mean()
    delta = np.diff(c); up = np.where(delta>0, delta, 0); dn = np.where(delta<0, -delta, 0)
    au = pd.Series(up).ewm(alpha=1/14, adjust=False).mean().iloc[-1]; ad = pd.Series(dn).ewm(alpha=1/14, adjust=False).mean().iloc[-1]
    rsi = 100 - 100/(1 + au/max(ad,1e-12))
    v = df["volume"].astype(float).values
    rows.append({
        "name": name, "last_date": str(df["date"].iloc[-1].date()), "close": c[-1],
        "d1": (c[-1]/c[-2]-1)*100, "d5": (c[-1]/c[-6]-1)*100, "d20": (c[-1]/c[-21]-1)*100,
        "d60": (c[-1]/c[-61]-1)*100, "d250": (c[-1]/c[-251]-1)*100 if len(c)>251 else np.nan,
        "dd52": (c[-1]/hi252-1)*100, "off_low": (c[-1]/lo252-1)*100,
        "hv10": hv(10), "hv20": hv(20), "hv60": hv(60), "hv120": hv(120), "hv250": hv(250),
        "atr14pct": atr/c[-1]*100, "rsi14": rsi,
        "vol5_60": (v[-5:].mean()/v[-60:].mean()),
        "vs_ma20": (c[-1]/ma20-1)*100, "vs_ma60": (c[-1]/ma60-1)*100,
    })
out = pd.DataFrame(rows)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 50); pd.set_option("display.float_format", lambda x: f"{x:,.1f}")
print(out.to_string(index=False))
out.to_csv(os.path.join(D, "stats_summary.csv"), index=False)