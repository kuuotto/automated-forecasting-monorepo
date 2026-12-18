"""The design note's accounting identities: from forecast components to outcomes.

The panel forecasts each component (an industry's real output, an
occupation's unemployment rate, ...) as a distribution: five quantiles, not
one number. To get the distribution of an outcome such as GDP growth,
simulate.py runs a Monte Carlo simulation: it draws one value of every
component, computes the outcomes from those values with the identities
below, and repeats this thousands of times. One complete set of draws is
called a *world*. An outcome's spread across worlds is its forecast.

Each component has a short symbol, defined in components.json:
Q is an industry's real value added, u an occupation's unemployment rate,
and so on. A 2025 starting value has the same symbol followed by 0 (N0,
u0). The code below mostly uses these symbols as variable names.

compute() takes all the worlds at once. Each component arrives as a numpy
array, keyed by its symbol, whose first axis is the world. The other axes are
what the component is broken down by. For example, real value added is
forecast for each year and industry, so fut["Q"][w, t, i] is world w's real
value added for industry i in forecast year t. The three arguments:

    base   the starting values for 2025. These also differ from world to
           world, because the panel gives them as quantiles too.
    fut    the forecast components, for every forecast year.
    gaps   each forecast year's distance from the one before: 1 through
           2030, then 5.

Every returned series starts with 2025, so it has one more year than the
forecast. A growth rate is annual (over a five-year gap, the average annual
rate) and is NaN for 2025, which has no year before it. Pay per hour is
multiplied by 1000 because the 2025 nominal value added (N0) is in US$
billions and hours worked (H0) are in millions.

Besides the outcomes, compute() returns the inputs themselves (keyed "in." +
symbol) and a few intermediate totals, so the page can show how each outcome
is built up.
"""
import numpy as np


def _with_base(base_value, fut_value):
    """Put the 2025 value in front of the forecast years, so the series starts in 2025.

    base_value has no year axis; fut_value has one, after the world axis. The
    result has one more year than fut_value."""
    return np.concatenate([np.asarray(base_value)[:, None], fut_value], axis=1)


def _rate(ratio, gaps):
    """Turn growth factors into annual growth rates.

    ratio[:, t] is how much something grew from the previous forecast year to
    year t (1.10 means 10%). Over a gap of g years the annual rate is
    ratio ** (1 / g) - 1. A NaN goes in front for 2025, which has no year before
    it, so the result lines up with the other series."""
    g = np.asarray(gaps, dtype=float).reshape((1, -1) + (1,) * (ratio.ndim - 2))
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.power(ratio, 1 / g) - 1
    return np.concatenate([np.full_like(r[:, :1], np.nan), r], axis=1)


def _contributions(log_parts, log_total, gaps):
    """Parts of a growth rate that add up to it exactly.

    log_parts[:, t, i] is part i's share of the log growth from the previous
    forecast year to year t; the parts sum to log_total[:, t]. Each part's
    annual log growth is scaled by expm1(a) / a, where a is the total's annual
    log growth, so the parts add up to the annual rate itself, not to its log.
    Percentage points, with NaN in front for 2025."""
    g = np.asarray(gaps, dtype=float).reshape(1, -1)
    a = log_total / g
    with np.errstate(invalid="ignore", divide="ignore"):
        scale = np.where(np.abs(a) > 1e-12, np.expm1(a) / a, 1.0)
    parts = log_parts / g[..., None] * scale[..., None] * 100
    return np.concatenate([np.full_like(parts[:, :1], np.nan), parts], axis=1)


def compute(base, fut, gaps, private_nonfarm=None, job_groups=()):
    """Apply the identities in every world: components in, outcomes out.

    Returns (outcomes, counts). outcomes maps each outcome's name (gdp_growth,
    unemployment_rate, ...) to an array with a world axis and a year axis, plus
    an industry or occupation axis for outcomes broken down by one.

    Two arguments say which industries and occupations some outcomes cover
    (spec.private_nonfarm and spec.job_groups give them from components.json):

        private_nonfarm  True or False per industry: the industries the
                         private nonfarm productivity and TFP cover. All of
                         them when not given.
        job_groups       [(group id, [positions of its occupation groups])]:
                         each group's employment as a share of the labor force
                         is returned as "jobs.<group id>".

    counts records two corrections made to the panel's draws, which simulate.py
    reports so you can see how often they were needed: share_sum is what each
    industry's occupation shares added up to before being rescaled to 1, and
    automation_rescaled marks where the two automation shares summed above 1
    and were scaled down.

    The steps follow the design note ("Initial economy model for the
    dashboard"); see it for the economics behind them."""
    W = base["N0"].shape[0]
    ones_i = np.ones_like(base["N0"])
    Q = _with_base(ones_i, fut["Q"])
    P = _with_base(ones_i, fut["P"])
    PI = _with_base(ones_i, fut["pi"])
    K = _with_base(ones_i, fut["K"])
    lam = _with_base(base["lambda0"], fut["lambda"])

    # Output: nominal value added, weights, the Fisher chain, contributions, the deflator.
    N_i = base["N0"][:, None, :] * Q * P                       # (W, T+1, I)
    N = N_i.sum(-1)
    w = N_i / N[..., None]
    x = Q[:, 1:] / Q[:, :-1]
    laspeyres = (w[:, :-1] * x).sum(-1)
    paasche = 1 / (w[:, 1:] / x).sum(-1)
    step = np.sqrt(laspeyres * paasche)                          # G_t / G_t'
    G = np.concatenate([np.ones((W, 1)), np.cumprod(step, axis=1)], axis=1)
    wbar = (w[:, :-1] + w[:, 1:]) / 2
    sector_growth = _rate(x, gaps)
    sector_contribution = np.concatenate([np.full((W, 1, w.shape[-1]), np.nan), sector_growth[:, 1:] * wbar], axis=1)
    D = N / (N[:, :1] * G)

    # Hours and labor productivity.
    H_i = base["H0"][:, None, :] * Q / PI
    H = H_i.sum(-1)
    LP = G / (H / H[:, :1])

    # Employment by industry and occupation; the occupation shares renormalized in every world.
    E_i = np.concatenate([base["E0"][:, None, :], H_i[:, 1:] / fut["h"]], axis=1)
    sig_raw = np.concatenate([base["sigma0"][:, None], fut["sigma"]], axis=1)   # (W, T+1, I, O)
    sig_sum = sig_raw.sum(-1)
    sig = sig_raw / sig_sum[..., None]
    E_io = E_i[..., None] * sig
    E_o = E_io.sum(-2)                                           # (W, T+1, O)
    E = E_i.sum(-1)

    # Unemployment and participation.
    u = np.concatenate([base["u0"][:, None], fut["u"]], axis=1)
    n = np.concatenate([base["n0"][:, None], fut["n"]], axis=1)
    pop = np.concatenate([base["Pop0"][:, None], fut["Pop"]], axis=1)
    U_o = E_o * u / (1 - u)
    L = (E + U_o.sum(-1)) / (1 - n)

    # Capital, TFP, the labor share and pay per hour.
    lbar = (lam[:, :-1] + lam[:, 1:]) / 2
    dlnA_i = np.log(x) - (1 - lbar) * np.log(K[:, 1:] / K[:, :-1]) - lbar * np.log(H_i[:, 1:] / H_i[:, :-1])
    dlnA = (wbar * dlnA_i).sum(-1)
    tfp_growth = _rate(np.exp(dlnA), gaps)
    TFP = np.concatenate([np.ones((W, 1)), np.exp(np.cumsum(dlnA, axis=1))], axis=1)
    LAM = (w * lam).sum(-1)
    c = LAM * N / H * 1000                                       # dollars per hour, current prices

    # Wages: consumer prices relative to their own 2025 value.
    C = np.concatenate([base["C0"][:, None], fut["C"]], axis=1)
    C = C / C[:, :1]
    real_pay = c / C / c[:, :1]
    p10 = np.concatenate([base["p10_0"][:, None], fut["p10"]], axis=1)
    p50 = np.concatenate([base["p50_0"][:, None], fut["p50"]], axis=1)
    p90 = np.concatenate([base["p90_0"][:, None], fut["p90"]], axis=1)
    omega = np.concatenate([base["omega0"][:, None], fut["omega"]], axis=1)
    eci = np.concatenate([base["ECI0"][:, None], fut["ECI"]], axis=1)

    # Automation: shares above one in sum are scaled down to one.
    sA = np.concatenate([base["sA0"][:, None], fut["sA"]], axis=1)
    sM = np.concatenate([base["sM0"][:, None], fut["sM"]], axis=1)
    rA = np.concatenate([base["rA0"][:, None], fut["rA"]], axis=1)
    rM = np.concatenate([base["rM0"][:, None], fut["rM"]], axis=1)
    over = sA + sM > 1
    scale = np.where(over, 1 / (sA + sM), 1.0)
    sA, sM = sA * scale, sM * scale
    m = (1 - sA - sM) + sA * rA + sM * rM
    per_gdp = (E_o / G[..., None]) / (E_o[:, :1] / G[:, :1, None])
    d = per_gdp / (m / m[:, :1])
    absorbed = (E_o * (m[:, :1] / m - 1)).sum(-1)

    # Private nonfarm industries: the same chain, hours and TFP over those industries only, with their
    # shares of the group's nominal value added as weights.
    pnf = np.ones(w.shape[-1], dtype=bool) if private_nonfarm is None else np.asarray(private_nonfarm, dtype=bool)
    N_p = (N_i * pnf).sum(-1)
    w_p = N_i * pnf / N_p[..., None]
    step_p = np.sqrt((w_p[:, :-1] * x).sum(-1) / (w_p[:, 1:] / x).sum(-1))
    H_p = (H_i * pnf).sum(-1)
    G_p = np.concatenate([np.ones((W, 1)), np.cumprod(step_p, axis=1)], axis=1)
    LP_p = G_p / (H_p / H_p[:, :1])
    dlnLP_p = np.log(LP_p[:, 1:] / LP_p[:, :-1])
    wbar_p = (w_p[:, :-1] + w_p[:, 1:]) / 2
    # Productivity: each industry's own productivity growth, weighted; the rest is hours moving between
    # industries with different output per hour (the reallocation).
    lp_own = _contributions(wbar_p * np.log(PI[:, 1:] / PI[:, :-1]), dlnLP_p, gaps)
    lp_growth_p = _rate(np.exp(dlnLP_p), gaps) * 100
    # TFP: the industries' TFP growth, weighted, is the group's, so its parts add up with nothing left over.
    dlnA_p = (wbar_p * dlnA_i).sum(-1)

    # Unemployment, participation and the job groups, each split into parts that add up to it.
    U = L - E                                                    # unemployed: in an occupation group, or not (n)
    E_o_lf = E_o / L[..., None] * 100

    out = {
        "gdp_growth": _rate(step, gaps) * 100,
        "gdp_index": G,
        "nominal_gdp": N / 1000,                                 # US$ trillions
        "inflation_gdp": _rate(D[:, 1:] / D[:, :-1], gaps) * 100,
        "inflation_pce": _rate(C[:, 1:] / C[:, :-1], gaps) * 100,
        "lp_growth": _rate(LP[:, 1:] / LP[:, :-1], gaps) * 100,
        "tfp_growth": tfp_growth * 100,
        "tfp_index": TFP,
        "employment": E,
        "unemployment_rate": (1 - E / L) * 100,
        "lfpr": L / pop * 100,
        "epop": E / pop * 100,
        "labor_share": LAM * 100,
        "pay_per_hour": c,
        "real_pay_index": real_pay,
        "real_pay_growth": _rate(real_pay[:, 1:] / real_pay[:, :-1], gaps) * 100,
        "real_pay_lp": LP,
        "real_pay_labor_share": LAM / LAM[:, :1],
        "real_pay_price_gap": D / C,
        "real_median_earnings": p50 / C,
        "ratio_90_10": p90 / p10,
        "eci_real": eci / eci[:, :1] / C,
        "work_absorbed": absorbed,
        "sector_growth": sector_growth * 100,
        "sector_contribution": sector_contribution * 100,
        "sector_share": w * 100,
        "occupation_employment": E_o,
        "occupation_employment_change": (E_o / E_o[:, :1] - 1) * 100,   # percent since 2025, world by world
        "occupation_unemployment": u * 100,
        "occupation_premium": omega / p50[..., None],
        "occupation_time": m,
        "occupation_demand": d,
        # Private nonfarm productivity and TFP, and their parts by industry (zero outside the group).
        "lp_growth_pnf": lp_growth_p,
        "sector_lp_growth": _rate(PI[:, 1:] / PI[:, :-1], gaps) * 100,
        "sector_lp_contribution": lp_own,
        "lp_reallocation": lp_growth_p - lp_own.sum(-1),         # NaN for 2025, like the growth rate
        "tfp_growth_pnf": _rate(np.exp(dlnA_p), gaps) * 100,
        "sector_tfp_growth": _rate(np.exp(dlnA_i), gaps) * 100,
        "sector_tfp_contribution": _contributions(wbar_p * dlnA_i, dlnA_p, gaps),
        "pnf_output_index": G_p,
        "pnf_hours": H_p,                                        # millions of hours
        "pnf_lp_index": LP_p,                                    # 2025 = 1
        "pnf_tfp_index": np.concatenate([np.ones((W, 1)), np.exp(np.cumsum(dlnA_p, axis=1))], axis=1),
        # The labor share's parts: each industry's share of GDP times its labor share. They add up to it.
        "sector_labor_share_contribution": w * lam * 100,
        # Participation's parts: each industry's employed, and the unemployed, as % of the population.
        "sector_employment_pop": E_i / pop[..., None] * 100,
        "unemployed_pop": U / pop * 100,
        # Unemployment's parts: each occupation group's unemployed, and those with none, as % of the labor force.
        "occupation_unemployment_contribution": U_o / L[..., None] * 100,
        "unattached_unemployment": n * 100,
        # Each occupation group's employed as % of the labor force, and the job groups' totals.
        "occupation_employment_lf": E_o_lf,
        **{f"jobs.{gid}": E_o_lf[..., idx].sum(-1) for gid, idx in job_groups},
        # The intermediate totals the page's detail cards show between inputs and outcomes.
        "hours": H,                                              # millions of hours
        "unemployed": U_o.sum(-1),                               # millions, in an occupation group
        "labor_force": L,                                        # millions
        # The forecast inputs themselves, 2025 (the baselines) first, for the detail cards.
        # Percent where the component is a share; h for 2025 is hours over employment.
        "in.Q": Q, "in.P": P, "in.pi": PI, "in.K": K, "in.lambda": lam * 100,
        "in.h": np.concatenate([(base["H0"] / base["E0"])[:, None], fut["h"]], axis=1),
        "in.E": E_i,
        "in.u": u * 100, "in.n": n * 100, "in.Pop": pop, "in.C": C,
        "in.p10": p10, "in.p50": p50, "in.p90": p90,
    }
    counts = {"share_sum": sig_sum[:, 1:], "automation_rescaled": over[:, 1:]}
    return out, counts


def baseline_totals(base):
    """A check on the 2025 baselines: the economy-wide totals they add up to.

    Returns nominal GDP (US$ billions), employment (millions), and the
    unemployment rate and labor force participation rate (percent).
    simulate.py calls it on the panel's median baselines and compares the
    results with the official 2025 figures."""
    sig = base["sigma0"] / base["sigma0"].sum(-1, keepdims=True)
    E_o = (base["E0"][..., None] * sig).sum(-2)
    E = base["E0"].sum(-1)
    U = (E_o * base["u0"] / (1 - base["u0"])).sum(-1)
    L = (E + U) / (1 - base["n0"])
    return {"nominal_gdp": base["N0"].sum(-1), "employment": E,
            "unemployment_rate": (1 - E / L) * 100, "lfpr": L / base["Pop0"] * 100}
