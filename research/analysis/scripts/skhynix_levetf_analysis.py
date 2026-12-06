#!/usr/bin/env python3
"""SK Hynix (000660) leveraged-ETF risk analysis — self-computed, no external libs.

Reads raw daily closes (research/data/krx/skhynix_000660_daily_2025-2026.csv,
parsed from Naver siseJson) and computes, locally:
  1. realized volatility over multiple windows (sample std of daily log-returns x sqrt(252))
  2. +2x "flat-year" decay across cost scenarios (Avellaneda & Zhang 2010 / Cheng & Madhavan 2009)
  3. equal-sigma path simulation: trend vs choppy (isolates path-dependence)
  4. Monte Carlo distribution of +2x 1y return under several drift assumptions
     plus a demeaned bootstrap of real returns (keeps real fat tails, strips drift)

Honesty: sigma is computed from real prices (high quality). Drift is unknowable and
is therefore swept as an explicit assumption axis, never taken from the historical run.
All decay/MC outputs are model estimates (mark W), not predictions.
"""
import os, csv, math, random, statistics

random.seed(20260627)
ANN = 252  # trading-day annualization

HERE = os.path.dirname(os.path.abspath(__file__))
CSV = os.path.join(HERE, "..", "data", "krx", "skhynix_000660_daily_2025-2026.csv")
# fallback to repo-absolute if run from elsewhere
if not os.path.exists(CSV):
    CSV = os.path.join(HERE, "..", "..", "data", "krx", "skhynix_000660_daily_2025-2026.csv")


def load_closes(path):
    dates, closes = [], []
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            dates.append(row["date"]); closes.append(float(row["close"]))
    return dates, closes


def stdev(xs):
    n = len(xs); m = sum(xs) / n
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))  # sample, ddof=1


def main():
    dates, closes = load_closes(CSV)
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    print(f"data: {dates[0]}..{dates[-1]}  days={len(closes)}  last_close={closes[-1]:,.0f} KRW  rets={len(rets)}")

    # ---- 1. realized vol windows ----
    print("\n[1] REALIZED VOLATILITY (self-computed)")
    print(f"{'window':>10} | {'n':>4} | {'daily_std':>9} | {'ann_sigma':>9} | {'sigma^2':>8}")
    sig = {}
    for name, k in [("full", 0), ("1y", 252), ("6m", 126), ("3m", 63), ("30d", 21)]:
        w = rets[-k:] if k else rets
        sd = stdev(w); s = sd * math.sqrt(ANN); sig[name] = s
        print(f"{name:>10} | {len(w):>4} | {sd:>9.5f} | {s*100:>8.1f}% | {s**2:>8.4f}")

    # ---- 2. +2x flat-year decay; ln(L/L0) = -(x^2-x)/2 * sigma^2 - cost  (x=2 -> coeff 1) ----
    print("\n[2] +2x FLAT-YEAR DECAY (S_T=S_0)")
    costs = [("var-only", 0.0), ("KODEX~3.3%", 0.033), ("7709 15%", 0.15), ("7709 40%", 0.40)]
    print(f"{'sigma':>14} | " + " | ".join(f"{n:>10}" for n, _ in costs))
    for name in ["full", "1y", "6m", "3m"]:
        s = sig[name]
        cells = [f"{(math.exp(-1.0*s*s - c)-1)*100:>9.1f}%" for _, c in costs]
        print(f"{name:>6} {s*100:>5.0f}%   | " + " | ".join(cells))

    # ---- 3. equal-sigma path sim (trend vs choppy) ----
    print("\n[3] EQUAL-SIGMA PATHS (daily sigma fixed at 1y level)")
    S_D = stdev(rets[-252:])
    def plus2x(glist, cost=0.0):
        dc = cost / ANN; L = 1.0
        for g in glist:
            f = (1 + 2 * (math.exp(g) - 1)) * (1 - dc)
            L = L * f if f > 0 else 0.0
        return L - 1.0
    def path(target):  # daily g = m +/- s, ends at target net, std = s
        m = math.log(1 + target) / ANN
        return [m + (S_D if i % 2 == 0 else -S_D) for i in range(ANN)]
    print(f"{'scenario':>16} | {'underlying':>10} | {'+2x(0%)':>9} | {'+2x(25%)':>9} | {'naive2x':>9}")
    for nm, tgt in [("choppy/flat", 0.0), ("up +50%", .5), ("up +100%", 1.0), ("down -30%", -.3), ("down -50%", -.5)]:
        g = path(tgt); u = math.exp(sum(g)) - 1
        print(f"{nm:>16} | {u*100:>9.1f}% | {plus2x(g)*100:>8.1f}% | {plus2x(g,.25)*100:>8.1f}% | {((1+u)**2-1)*100:>8.1f}%")
    # real path
    rg = rets[-252:]; ur = math.exp(sum(rg)) - 1
    print(f"{'REAL last 252d':>16} | {ur*100:>9.1f}% | {plus2x(rg)*100:>8.1f}% | {plus2x(rg,.25)*100:>8.1f}% | {((1+ur)**2-1)*100:>8.1f}%")

    # ---- 4. Monte Carlo: +2x 1y return distribution ----
    print("\n[4] MONTE CARLO +2x 1y RETURN (paths=50000, sigma=1y real)")
    NP = 50000
    def pct(xs, p):
        xs = sorted(xs); k = (len(xs) - 1) * p; f = math.floor(k); c = math.ceil(k)
        return xs[f] if f == c else xs[f] * (c - k) + xs[c] * (k - f)
    def run(gen, tag):
        L0, L25 = [], []
        for _ in range(NP):
            g = gen(); dc0 = 1.0; dc25 = 1 - 0.25 / ANN; a = b = 1.0
            for x in g:
                fac = 1 + 2 * (math.exp(x) - 1)
                a = a * fac if a > 0 else 0.0
                b = b * fac * dc25 if b > 0 else 0.0
            L0.append(a - 1); L25.append(b - 1)
        ploss = sum(1 for v in L0 if v < 0) / NP
        p90 = sum(1 for v in L0 if v < -0.9) / NP
        print(f"  {tag}")
        print(f"     +2x(0%) : med {pct(L0,.5)*100:>7.1f}% | mean {statistics.fmean(L0)*100:>8.1f}% | "
              f"p5 {pct(L0,.05)*100:>6.1f}% | p95 {pct(L0,.95)*100:>8.1f}% | P(loss) {ploss*100:.0f}% | P(<-90%) {p90*100:.0f}%")
        print(f"     +2x(25%): med {pct(L25,.5)*100:>7.1f}% | mean {statistics.fmean(L25)*100:>8.1f}%")
    for mu in [-0.30, 0.0, 0.30, 0.70]:
        md = mu / ANN
        run(lambda md=md: [random.gauss(md, S_D) for _ in range(ANN)], f"GBM drift {mu:+.0%}/yr")
    mean_r = statistics.fmean(rets[-252:]); dem = [r - mean_r for r in rets[-252:]]
    run(lambda: [random.choice(dem) for _ in range(ANN)], "BOOTSTRAP real-tails, drift 0")


if __name__ == "__main__":
    main()
