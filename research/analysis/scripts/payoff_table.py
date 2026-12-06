def cbbc_pay(S_T, call_level, strike, ratio, price, bull):
    if bull:
        called = S_T <= call_level
        resid = (call_level - strike)/ratio
        return resid if called else (S_T - strike)/ratio
    else:
        called = S_T >= call_level
        resid = (strike - call_level)/ratio
        return resid if called else (strike - S_T)/ratio
def war_pay(S_T, strike, ratio, price, is_call):
    v = max(S_T-strike,0)/ratio if is_call else max(strike-S_T,0)/ratio
    return v
tests=[("华虹 熊证 68265", "cbbc", dict(call_level=90, strike=92, ratio=100, price=0.153, bull=False), [65,70,72,74.95,78.5,85,90]),
       ("中芯 牛证 67283", "cbbc", dict(call_level=45, strike=44.4, ratio=100, price=0.088, bull=True), [45,48,50,52.4,55,58,62]),
       ("华虹 认沽 25502", "war", dict(strike=89.95, ratio=100, price=0.167, is_call=False), [65,70,74.95,80,85,90]),
       ("华虹 认沽 28874", "war", dict(strike=88, ratio=100, price=0.142, is_call=False), [65,70,74.95,80,85]),
       ("中芯 认沽 28902", "war", dict(strike=60, ratio=50, price=0.161, is_call=False), [45,48,52.4,55,58]),
       ("中芯 认购 18149", "war", dict(strike=55, ratio=100, price=0.083, is_call=True), [52.4,55,58,63.3,68,72])]
for name,kind,par,spots in tests:
    print("\n=== %s（成本 %.3f）===" % (name,par["price"]))
    print("  到期标的   权证价值   盈亏%")
    for S in spots:
        v = cbbc_pay(S,par["call_level"],par["strike"],par["ratio"],par["price"],par["bull"]) if kind=="cbbc" else war_pay(S,par["strike"],par["ratio"],par["price"],par["is_call"])
        print("   %7.2f   %8.4f   %+7.1f%%" % (S, v, (v/par["price"]-1)*100))
