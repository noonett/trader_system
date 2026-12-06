import re,json,urllib.request
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
u="https://www.etnet.com.hk/mobile/tc/stocks/quote_cbbc.php?code=6869"
c=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=30).read().decode("utf-8","replace")
t=re.sub(r"<[^>]+>","|",c); t=re.sub(r"\|+","|",t)
tok=[x.strip() for x in t.split("|")]
out=[]; i=0
while i < len(tok):
    if re.fullmatch(r"\d{5}", tok[i]) and i+1 < len(tok) and ("牛" in tok[i+1] or "熊" in tok[i+1]):
        code=tok[i]; name=tok[i+1]; typ="牛" if "牛" in name else "熊"
        j=i+2; buf=[]
        while j < len(tok) and not re.fullmatch(r"\d{2}/\d{2}/\d{4}", tok[j]) and len(buf)<8:
            buf.append(tok[j]); j+=1
        if j < len(tok) and len(buf)>=3:
            try:
                lvl=float(buf[-1]); strike=float(buf[-2]); price=float(buf[0])
                out.append(dict(code=code,name=name,typ=typ,lvl=lvl,strike=strike,price=price,exp=tok[j]))
            except: pass
        i=j+1
    else: i+=1
print("parsed",len(out))
S=124.0
for d in out:
    d["buf"]=(S-d["lvl"])/S if d["typ"]=="牛" else (d["lvl"]-S)/S
    d["g"]=S/abs(S-d["lvl"]) if abs(S-d["lvl"])>0 else 0
out.sort(key=lambda x:(x["typ"],x["lvl"]))
for d in out[:24]:
    print("%s %s %s 收回%.1f 行使%.1f 缓冲%+.1f%% 杠杆≈%.1fx 价%.3f %s"%(d["code"],d["typ"],d["name"],d["lvl"],d["strike"],d["buf"]*100,d["g"],d["price"],d["exp"]))
json.dump(out,open("research/data/hk/cbbc_yofc.json","w"),ensure_ascii=False,indent=1)
