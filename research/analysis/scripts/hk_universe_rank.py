import numpy as np, pandas as pd, re
df=pd.read_csv("research/data/hk/univ_screen_2026-10-16.csv")
df["base_z"]=df.base26/(df.hv20*np.sqrt(20/252))
def sector(n):
    rules=[("半导体",["中芯","華虹","華虹宏力","ASM","復旦","瀾起","晶門","宏光"]),
           ("科技硬件",["小米","舜宇","瑞聲","比亞迪電子","聯想","中興","高偉","丘鈦","鴻騰"]),
           ("互联网",["騰訊","阿里","美團","京東","快手","網易","百度","嗶哩","攜程","同程","貝殼","金山","金蝶","商湯","地平線"]),
           ("金融",["銀行","保險","友邦","平安","國壽","太保","新華","財險","中信","海通","國泰君安","中金","港交所","匯豐","渣打","恒生"]),
           ("地产建筑",["地產","置業","新鴻基","長實","恒基","九龍","信和","華潤置地","中國海外","龍湖","碧桂園","萬科","建築","中鐵","中交"]),
           ("能源材料",["石油","石化","海油","神華","煤","能源","電","有色","鋼","鋁","銅","紫金","洛陽","贛鋒","鋰","金"]),
           ("汽车",["汽車","比亞迪","吉利","長城","理想","小鵬","蔚來","零跑","東風","廣汽"]),
           ("医药",["藥","生物","醫療","健康","醫","石藥","信達","百濟","翰森","中生"]),
           ("消费",["食品","飲料","啤酒","蒙牛","農夫","海底撈","百威","華潤啤酒","康師傅","統一","李寧","安踏","申洲","周大福","泡泡"]),
           ("工业运输",["航","運","物流","快遞","中遠","東方海外","招商","機械","重工","中車","三一"]),
           ("博彩",["金沙","銀河","永利","澳博","美高梅","新濠"]),]
    for s,kws in rules:
        if any(k in n for k in kws): return s
    return "其他"
df["sector"]=df.name.apply(sector)
pd.set_option("display.width",250); pd.set_option("display.max_columns",40)
cols=["code","name","sector","close","dd","d5","d20","hv20","atr","adt","n26","base26","win26","base_z"]
liq=df[df.adt>=300].copy()
print("=== A. 基准率排名（ADT≥3亿，n≥3，按 base_z）===")
a=liq[(liq.n26>=3)].sort_values("base_z",ascending=False).head(18)
print(a[cols].to_string(index=False,float_format=lambda x:f"{x:,.1f}"))
print("\n=== B. 深度回撤 + 流动性（DD≤-30%，ADT≥5亿，按 DD）===")
b=liq[(liq.dd<=-30)].sort_values("dd").head(18)
print(b[cols].to_string(index=False,float_format=lambda x:f"{x:,.1f}"))
print("\n=== C. 甜点区：DD≤-25%、基准率>0、ADT≥3亿 ===")
c=liq[(liq.dd<=-25)&(liq.base26>0)&(liq.n26>=3)].sort_values("base_z",ascending=False)
print(c[cols].to_string(index=False,float_format=lambda x:f"{x:,.1f}"))
print("\n=== D. 各板块中位数（DD / 基准率）===")
print(df.groupby("sector").agg(n=("code","count"),dd_med=("dd","median"),base_med=("base26","median"),adt_med=("adt","median")).sort_values("dd_med").to_string(float_format=lambda x:f"{x:,.1f}"))