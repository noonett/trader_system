import json, os, sys, time, urllib.request, urllib.parse

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
OUT = "research/data/hk"

SECIDS = {
 "1347": "116.01347", "0763": "116.00763", "0981": "116.00981", "0522": "116.00522",
 "1385": "116.01385", "6809": "116.06809", "7709": "116.07709", "3033": "116.03033",
 "2800": "116.02800", "HSI": "100.HSI", "9988": "116.09988", "1810": "116.01810",
 "2382": "116.02382", "2018": "116.02018", "A_688347": "1.688347", "A_688981": "1.688981",
 "A_000063": "0.000063", "HSTECH_ETF": "116.03033",
}

def fetch(secid, klt=101, fqt=1, beg="20240101", lmt=10000):
    q = dict(secid=secid, fields1="f1,f2,f3,f4,f5,f6",
             fields2="f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
             klt=str(klt), fqt=str(fqt), beg=beg, end="20500101", lmt=str(lmt))
    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))

os.makedirs(OUT, exist_ok=True)
summary = []
for name, secid in SECIDS.items():
    try:
        j = fetch(secid)
        d = j.get("data")
        if not d:
            summary.append((name, "NO DATA")); continue
        kl = d["klines"]
        p = os.path.join(OUT, "kline_%s.csv" % name)
        with open(p, "w", encoding="utf-8") as f:
            f.write("date,open,close,high,low,volume,amount,amplitude,pct_chg,turnover,pe\n")
            f.write("\n".join(kl))
        summary.append((name, "%s n=%d last=%s" % (d["name"], len(kl), kl[-1][:40])))
    except Exception as e:
        summary.append((name, "ERR %s" % e))
    time.sleep(0.2)
for s in summary: print(s[0], "|", s[1])