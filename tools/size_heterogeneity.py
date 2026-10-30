"""Heterogeneity of the within-campaign slope β₁ on ln V by campaign size (review remark 1).

    python3 tools/size_heterogeneity.py --mapping M.csv --events E.csv [--B 9999] [--seed 20261015]
                                        [--ci] [--out results.csv] [--per-campaign slopes.csv]

The primary GLM (9) weights every campaign-hour by its impressions, so β₁ is an impression-weighted
average of within-campaign slopes and is dominated by the largest campaigns. This tool reports three
complements, all on the script's own cleaned panel and design (`load_and_clean`, `_design`):

  A  Interaction: model (9) plus ln V × s_c, where s_c = ln(median hourly impressions of the campaign),
     centred at the unweighted mean over campaigns (the size measure behind the quartiles of table 6).
     θ = change in the within-campaign slope per e-fold of campaign size; β₁ is then the slope at the
     mean (log) campaign size. One test replaces the four quartile-wise tests.
  B  Campaign-equal weights: model (9) with every campaign's impressions rescaled to the same total,
     so each campaign contributes equally to the likelihood (an unweighted-by-size β₁).
  C  Mean group (Pesaran–Smith): a separate binomial GLM ln V slope b_c for every campaign, with the
     hour-of-day and day-of-week effects fixed at their pooled model-(9) values (offset); reports the
     unweighted mean of b_c with SE = sd(b_c)/√G, the median, the share of negative slopes, means by
     size quartile and the Spearman correlation of b_c with s_c.

Inference for A and B: cluster-robust (campaign) Wald and the restricted wild cluster score bootstrap of
wild_cluster_bootstrap.ScoreBootstrap (Rademacher and Webb weights). For B the bootstrap runs on the
rescaled counts, which is the score bootstrap of the weighted likelihood.
The per-campaign table (--per-campaign) contains campaign identifiers: keep it local.
"""
import argparse
import contextlib
import io
import os
import time

os.environ.setdefault("MPLBACKEND", "Agg")

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

from wild_cluster_bootstrap import WEBB, ScoreBootstrap, load_script


def campaign_size(df):
    s = np.log(df.groupby("campaign")["impr"].median())
    return s - s.mean()


def fit_binomial(clicks, impr, X, groups):
    y = np.column_stack([clicks, impr - clicks]).astype(float)
    return sm.GLM(y, X, family=sm.families.Binomial()).fit(cov_type="cluster", cov_kwds={"groups": groups})


def boot(X, clicks, impr, groups, param, b, se, B, seed, want_ci):
    sb = ScoreBootstrap(X=X, clicks=clicks, impr=impr, groups=groups, param=param)
    out = {}
    for wname, choices in (("Rademacher", np.array([-1.0, 1.0])), ("Webb", WEBB)):
        V = np.random.default_rng(seed).choice(choices, size=(B, sb.G))
        out[f"{wname} p"] = sb.pvalue(0.0, V)[0]
        if want_ci:
            out[f"{wname} 95% CI lo"], out[f"{wname} 95% CI hi"] = sb.ci(b, se, V)
    return out


def row(spec, param, m, extra):
    lo, hi = (float(v) for v in m.conf_int().loc[param])
    r = {"spec": spec, "param": param, "estimate": float(m.params[param]), "cluster SE": float(m.bse[param]),
         "cluster 95% CI lo": lo, "cluster 95% CI hi": hi, "cluster p": float(m.pvalues[param])}
    r.update(extra)
    return r


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--mapping", required=True)
    ap.add_argument("--events", required=True)
    ap.add_argument("--script", default=os.path.join(root, "ctr-monitor", "ctr_analysis.py"))
    ap.add_argument("--min-impr", type=int, default=10)
    ap.add_argument("--B", type=int, default=9999)
    ap.add_argument("--seed", type=int, default=20261015)
    ap.add_argument("--ci", action="store_true", help="also bootstrap 95 %% CIs by test inversion (slower)")
    ap.add_argument("--min-hours", type=int, default=24, help="minimum hours for a campaign slope in C")
    ap.add_argument("--out", help="write A/B/C summary rows as CSV")
    ap.add_argument("--per-campaign", help="write per-campaign slopes (C) as CSV — contains campaign ids")
    a = ap.parse_args()

    ca = load_script(a.script)
    ca.MIN_IMPRESSIONS = a.min_impr
    with contextlib.redirect_stdout(io.StringIO()):
        df, _, _ = ca.load_and_clean(a.mapping, a.events)
    s_c = campaign_size(df)
    G = df["campaign"].nunique()
    print(f"panel: N={len(df):,}  G={G}  campaign size s_c = ln(median impr/h), SD over campaigns {s_c.std():.3f}")
    rows = []

    # ---- reference: model (9) ----
    d, X, groups = ca._design(df)
    clicks, impr = d["clicks"].values.astype(float), d["impr"].values.astype(float)
    camp = pd.Series(groups, index=d.index)       # _design turns the campaign column into dummies
    m9 = fit_binomial(clicks, impr, X, groups)
    rows.append(row("(9) impression-weighted", "log_v", m9, {}))

    # ---- A: interaction ----
    t0 = time.time()
    XA = X.copy()
    XA["log_v_x_size"] = d["log_v"].values * camp.map(s_c).values
    mA = fit_binomial(clicks, impr, XA, groups)
    for param in ("log_v", "log_v_x_size"):
        bt = boot(XA, clicks, impr, groups, param, float(mA.params[param]), float(mA.bse[param]), a.B, a.seed, a.ci)
        rows.append(row("A interaction", param, mA, bt))
    print(f"A  slope at mean size {mA.params['log_v']:+.4f}   θ (ln V × size) {mA.params['log_v_x_size']:+.4f}  "
          f"cluster p={mA.pvalues['log_v_x_size']:.4f}  Rademacher p={rows[-1]['Rademacher p']:.4f}  "
          f"Webb p={rows[-1]['Webb p']:.4f}  [{time.time() - t0:.0f}s]", flush=True)

    # ---- B: campaign-equal weights ----
    t0 = time.time()
    tot = d["impr"].groupby(camp).transform("sum").values
    w = (impr.sum() / G) / tot
    cB, nB = clicks * w, impr * w
    mB = fit_binomial(cB, nB, X, groups)
    bt = boot(X, cB, nB, groups, "log_v", float(mB.params["log_v"]), float(mB.bse["log_v"]), a.B, a.seed, a.ci)
    rows.append(row("B campaign-equal weights", "log_v", mB, bt))
    print(f"B  β₁ campaign-equal {mB.params['log_v']:+.4f}  cluster p={mB.pvalues['log_v']:.4f}  "
          f"Rademacher p={bt['Rademacher p']:.4f}  Webb p={bt['Webb p']:.4f}  [{time.time() - t0:.0f}s]", flush=True)

    # ---- C: mean group with pooled time effects as offset ----
    tcols = [c for c in X.columns if c.startswith(("hour_of_day_", "day_of_week_"))]
    off = X[tcols].values @ m9.params[tcols].values
    per = []
    q_lab = ca.assign_size_quartiles(df)[0].groupby("campaign")["size_q"].first()
    for c, idx in camp.groupby(camp).indices.items():
        if len(idx) < a.min_hours or d["log_v"].values[idx].std() == 0:
            continue
        Xc = sm.add_constant(d["log_v"].values[idx].astype(float))
        yc = np.column_stack([clicks[idx], impr[idx] - clicks[idx]])
        try:
            mc = sm.GLM(yc, Xc, family=sm.families.Binomial(), offset=off[idx]).fit()
        except Exception:
            continue
        if not mc.converged:
            continue
        per.append({"campaign": c, "size quartile": q_lab.get(c), "s_c": float(s_c[c]), "hours": len(idx),
                    "b_c": float(mc.params[1]), "se_c": float(mc.bse[1])})
    P = pd.DataFrame(per)
    b = P["b_c"].values
    mg, se_mg = b.mean(), b.std(ddof=1) / np.sqrt(len(b))
    t = mg / se_mg
    p_mg = float(2 * stats.t.sf(abs(t), df=len(b) - 1))
    rho, p_rho = stats.spearmanr(P["s_c"], P["b_c"])
    rows.append({"spec": "C mean group", "param": "mean b_c", "estimate": mg, "cluster SE": se_mg,
                 "cluster 95% CI lo": mg - stats.t.ppf(0.975, len(b) - 1) * se_mg,
                 "cluster 95% CI hi": mg + stats.t.ppf(0.975, len(b) - 1) * se_mg, "cluster p": p_mg,
                 "G used": len(b), "median b_c": float(np.median(b)), "share negative": float((b < 0).mean()),
                 "Spearman rho(b_c, size)": float(rho), "Spearman p": float(p_rho)})
    print(f"C  mean group {mg:+.4f} (SE {se_mg:.4f}, t-test p={p_mg:.4f}, G={len(b)})  median {np.median(b):+.4f}  "
          f"negative {100 * (b < 0).mean():.0f} %  Spearman(b_c, size) ρ={rho:+.3f} p={p_rho:.4f}")
    for q, g in P.groupby("size quartile", observed=True):
        print(f"   {q:14} mean b_c {g['b_c'].mean():+.4f}  median {g['b_c'].median():+.4f}  n={len(g)}")

    if a.out:
        pd.DataFrame(rows).to_csv(a.out, index=False)
    if a.per_campaign:
        P.to_csv(a.per_campaign, index=False)


if __name__ == "__main__":
    main()
