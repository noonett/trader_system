import numpy as np, pandas as pd
w=pd.read_csv("research/data/hk/kline_7709.csv")
w["date"]=pd.to_datetime(w["date"]); w=w.sort_values("date").reset_index(drop=True)
for c in ("open","close","high","low"): w[c]=w[c].astype(float)
w["pc"]=w.close.shift(1)
w["gap"]=w.open/w.pc-1
w["oc"]=w.close/w.open-1
w["cc"]=w.close/w.pc-1
d=w.dropna(subset=["gap"])
print("=== 按开盘缺口分组：开盘买、收盘卖 ===")
print("  缺口区间        天数   胜率    均值      中位数")
for lo,hi,lab in [(-1,-0.05,"< -5%"),(-0.05,-0.02,"-5~-2%"),(-0.02,0,"-2~0%"),(0,0.02,"0~+2%"),(0.02,0.05,"+2~+5%"),(0.05,1,"> +5%")]:
    m=(d.gap>lo)&(d.gap<=hi)
    if m.sum()<3: 
        print("  %-12s %5d  (样本太少)" % (lab,m.sum())); continue
    print("  %-12s %5d   %5.1f%%  %+7.2f%%  %+7.2f%%" % (lab,m.sum(),(d.oc[m]>0).mean()*100,d.oc[m].mean()*100,d.oc[m].median()*100))

print("\n=== 缺口 vs 当日收盘方向（缺口回补？）===")
print("  gap<-3%%: n=%d, 开盘→收盘 均值 %+.2f%%, 收盘>开盘 比例 %.1f%%" % ((d.gap<-0.03).sum(), d.oc[d.gap<-0.03].mean()*100, (d.oc[d.gap<-0.03]>0).mean()*100))
print("  gap>+3%%: n=%d, 开盘→收盘 均值 %+.2f%%, 收盘>开盘 比例 %.1f%%" % ((d.gap>0.03).sum(), d.oc[d.gap>0.03].mean()*100, (d.oc[d.gap>0.03]>0).mean()*100))

print("\n=== 收益发生在哪一段？(均值, 年化前) ===")
print("  隔夜(昨收→今开): %+.2f%%/日" % (d.gap.mean()*100))
print("  日内(今开→今收): %+.2f%%/日" % (d.oc.mean()*100))
print("  合计(昨收→今收): %+.2f%%/日" % (d.cc.mean()*100))
print("\n=== 尾盘效应：最后90分钟无标的（韩股14:30收盘）——无法用日线检验 ===")
print("  可观测代理：日内振幅中位数 %.2f%%，收盘在当日区间中的位置（0=最低,1=最高）" % (((w.high-w.low)/w.close*100).median()))
pos=(w.close-w.low)/(w.high-w.low)
print("  收盘位置均值 %.2f / 中位数 %.2f（<0.5 = 收在区间下半部）" % (pos.mean(),pos.median()))