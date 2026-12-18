"""The composed instrument's forecasts: the page's detailed forecasts.

A detailed forecast is one the page builds up from parts instead of asking
for it directly: real GDP growth is computed from each industry's forecast
output and prices, the unemployment rate from each occupation group's
unemployment, and so on (identities.compute). OUTCOMES describes each one.
This module takes the simulation's summary of one run (simulate.py writes
simulation.json in the run's folder) and returns what a question's dialog
draws -- the `detailed` field build.py puts on that question:

    ensemble, by_model   the outcome by date and scenario, in the survey's own
                         cell shape {date: {scenario: {p10, p50, p90}}}, so the
                         page's charts and tables take it as they are
    items, measures      the parts the outcome is built from (industries or
                         occupation groups, and a few extra rows such as the
                         unemployed with no occupation), and what is shown for each
    breakdown            each measure for each part: the ensemble's cells, and
                         each model's medians
    diagram              the medians the "how it's built" diagram shows
    rationales           each model's rationale for each part, and the
                         rationales it wrote once per scenario (`general`)
    probabilities        each model's scenario probabilities, which weight its
                         unconditional forecast
    human                the forecast restated as the human survey asked it,
                         where it can be; else null, and `survey_note` says how
                         the two questions differ

Pure: takes the summary and the run's rows, calls nothing, needs no numpy.
"""
import json
from collections.abc import Callable
from typing import NamedTuple

from ... import config, runs as R
from . import spec as M


def scenarios():
    """The instrument's own AI scenarios, in full."""
    return M.load()["scenarios"]


def labels():
    """The instrument versions whose runs this module reads."""
    return [M.load()["instrument"]]


def load_sims(root, runs):
    """[(run_id, summary)] of the composed `runs` ([(run_id, rows)] under `root`) that have been simulated,
    oldest first. Names the ones that have not."""
    out = []
    for run_id, _ in runs:
        path = R.simulation_path(root or config.RUNS, run_id)
        if path.is_file():
            out.append((run_id, json.loads(path.read_text(encoding="utf-8"))))
        else:
            print(f"run {run_id} is left out: it has not been simulated (python3 -m eeai simulate {run_id})")
    return out


def check_publishable(sims, root=None, runs=()):
    """Raise ValueError unless every summary is real (not synthetic), from the panel (not a
    `--model` test), complete (no model skipped) and up to date: made from the run's
    answers as they are now. runs: [(run_id, rows)], the composed runs under `root`."""
    rows_of = dict(runs)
    for run_id, s in sims:
        if s.get("synthetic"):
            raise ValueError(f"EEAI publication: the simulation of {run_id} is synthetic")
        if s.get("off_panel"):
            raise ValueError(f"EEAI publication: the simulation of {run_id} is of a test of one model "
                             "outside the panel (run --model)")
        if s.get("skipped") or not s.get("systems"):
            raise ValueError(f"EEAI publication: the simulation of {run_id} is incomplete "
                             f"(skipped: {', '.join(s.get('skipped') or {}) or 'every model'})")
        # Simulations made before December 2026 have no fingerprint: only their models are compared.
        again = f"simulate it again (python3 -m eeai simulate {run_id})"
        if "answers_sha256" in s and s["answers_sha256"] != R.fingerprint(R.answers_path(root or config.RUNS, run_id)):
            raise ValueError(f"EEAI publication: the answers of {run_id} changed after it was simulated: {again}")
        if {r["label"] for r in rows_of.get(run_id, [])} != set(s["systems"]):
            raise ValueError(f"EEAI publication: the simulation of {run_id} is not of the models that answered: {again}")


def conditions(summary):
    """The forecasts a simulation has: the unconditional one, then one per scenario, in the instrument's order."""
    return [M.UNCONDITIONAL] + [sc for sc in M.scenario_ids(M.load()) if sc in summary["summaries"].get("ensemble", {})]


def _num(v, places=3):
    return None if v is None else round(v, places)


class _Reader:
    """Reads one summary's cells: a cell is one year's values, one per percentile in `percentiles`."""

    def __init__(self, summary):
        if "percentiles" not in summary:
            raise ValueError(f"the simulation of {summary.get('run_id')} predates the 10th and 90th "
                             "percentiles: simulate the run again")
        self.pcts = summary["percentiles"]
        self.years = [str(y) for y in summary["years"]]
        self.base = self.years[0]
        self.scenarios = conditions(summary)

    def at(self, cell, p):
        return cell[self.pcts.index(p)]

    def survey_cell(self, cell):
        """One year's values -> the survey's {p10, p50, p90}, or None when there is no median (2025's growth)."""
        if cell is None or self.at(cell, 50) is None:
            return None
        return {f"p{p}": _num(self.at(cell, p)) for p in (10, 50, 90)}

    def by_date(self, per_scenario, outcome):
        """{scenario: {outcome: [cell per year]}} -> {date: {scenario: survey cell}}, 2025 left out."""
        out = {}
        for sc in self.scenarios:
            for year, cell in zip(self.years, (per_scenario.get(sc) or {}).get(outcome) or []):
                c = self.survey_cell(cell)
                if year != self.base and c:
                    out.setdefault(year, {})[sc] = c
        return out


def _rationales(rows, item_block, items, general_blocks):
    """Each model's rationales, from the first row of its call, keyed why.<scenario>.<block>[.<part>].
    -> ({model: {scenario: {part: text}}} for `item_block`, written once per part,
        {model: {scenario: {block: text}}} for `general_blocks`, written once per scenario)."""
    per_item, general = {}, {}
    for row in rows:
        for key, text in ((row.get("call") or {}).get("rationales") or {}).items():
            parts = key.split(".")
            if len(parts) == 4 and parts[2] == item_block and parts[3] in items:
                per_item.setdefault(row["label"], {}).setdefault(parts[1], {})[parts[3]] = text
            elif len(parts) == 3 and parts[2] in general_blocks:
                general.setdefault(row["label"], {}).setdefault(parts[1], {})[parts[2]] = text
    return per_item, general


def windows(growth_key, index_key):
    """-> a to_survey function: the ensemble's forecast restated for a survey question that asks for growth
    annualized over five years, "between the beginning of 2025 and the beginning of 2030" (and of 2045 and
    2050). Its resolution compounds the annual growth rates of 2025 to 2029 (and of 2045 to 2049): growth
    from 2024's level to 2029's.

    2030: the model's index (growth_key's level, `index_key`) is 1 in 2025, so that window's growth factor
    is (1 + 2025's published growth) * the index in 2029, annualized. The step is increasing, so each
    percentile of the index gives the same percentile of the window. Without 2025's figure it is left out.
    2050 is approximate: the model's nearest window is 2046 to 2050, one year later than the survey's."""
    def restate(r, ens, growth_2025):
        out = {"2030": {}, "2050": {}, "growth_2025": growth_2025}
        i2029, i2050 = r.years.index("2029"), r.years.index("2050")
        for sc in r.scenarios:
            by = ens.get(sc)
            if not by:
                continue
            if growth_2025 is not None:
                window = [None if g is None else (((1 + growth_2025 / 100) * g) ** (1 / 5) - 1) * 100
                          for g in by[index_key][i2029]]
                out["2030"][sc] = r.survey_cell(window)
            out["2050"][sc] = r.survey_cell(by[growth_key][i2050])
        return out
    return restate


class Measure(NamedTuple):
    """What the bars in "How it's built" show for each part."""
    id: str
    key: str                    # the simulation's outcome with one value per part
    label: str
    unit: str                   # "% per year", "%" or "pp"
    about: str                  # one sentence above the bars
    decimals: int = 1
    signed: bool = False        # shown with its sign: a part of a total, which can be negative
    extra: dict = {}            # {extra row id: the simulation's outcome for that row}


class Outcome(NamedTuple):
    """How a question's detailed forecast is built, and what its dialog shows."""
    key: str                            # the simulation's outcome the card draws
    axis: str                           # what the parts are: components.json's "industries" or "occupations"
    measures: tuple
    extra_rows: dict = {}               # {row id: its name}: parts besides the industries or occupations
    members: Callable | None = None     # spec -> the positions of the parts shown; all of them when None
    item_block: str | None = None       # the rationale block written once per part and scenario
    general_blocks: tuple = ()          # the rationale blocks written once per scenario
    diagram: tuple = ()                 # the outcomes whose medians the diagram shows
    to_survey: Callable | None = None   # (reader, ensemble, the record's 2025 value) -> the survey's cells
    survey_note: str | None = None      # how the survey's question differs from this one


def _private_nonfarm(spec):
    return [k for k, keep in enumerate(M.private_nonfarm(spec)) if keep]


def _job_group(gid):
    return lambda spec: next(idx for g, idx in M.job_groups(spec) if g["id"] == gid)


# components.json's aggregates.job_groups, in its order: the BLS's high-level occupation groups.
JOB_GROUPS = ("management_professional", "service", "sales_office", "construction_maintenance", "production_transport")
JANUARY = "The experts were asked for the rate in January. This forecast is the average over the year."

# The outcomes the page can show: question id -> how its `detailed` field is made.
OUTCOMES = {
    "gdp_growth": Outcome(
        "gdp_growth", "industries", (
            Measure("growth", "sector_growth", "Industry growth", "% per year",
                    "Each industry's growth in real value added."),
            Measure("contribution", "sector_contribution", "Contribution to GDP growth", "pp",
                    "How many percentage points of GDP growth each industry accounts for.", 2, True)),
        item_block="output", diagram=("gdp_index", "nominal_gdp"), to_survey=windows("gdp_growth", "gdp_index")),
    "unemployment_rate": Outcome(
        "unemployment_rate", "occupations", (
            Measure("contribution", "occupation_unemployment_contribution", "Share of the labor force", "pp",
                    "Each group's unemployed as a share of the whole labor force. They add up to the unemployment rate.",
                    2, extra={"unattached": "unattached_unemployment"}),
            Measure("rate", "occupation_unemployment", "Group's own rate", "%",
                    "Each group's unemployed as a share of the group's labor force.")),
        extra_rows={"unattached": "No previous occupation"}, item_block="automation", general_blocks=("labor",),
        diagram=("employment", "unemployed", "labor_force"), survey_note=JANUARY),
    "participation_rate": Outcome(
        "lfpr", "industries", (
            Measure("share", "sector_employment_pop", "Share of the population", "pp",
                    "Each industry's employed, and the unemployed, as a share of the population aged 16 and over. "
                    "They add up to the participation rate.", 2, extra={"unemployed": "unemployed_pop"}),),
        extra_rows={"unemployed": "Unemployed"}, item_block="output", general_blocks=("labor",),
        diagram=("employment", "labor_force", "in.Pop"), survey_note=JANUARY.replace("rate", "participation rate")),
    "labor_productivity_growth": Outcome(
        "lp_growth_pnf", "industries", (
            Measure("growth", "sector_lp_growth", "Industry productivity growth", "% per year",
                    "Each industry's growth in real value added per hour worked."),
            Measure("contribution", "sector_lp_contribution", "Contribution", "pp",
                    "How many percentage points of productivity growth each industry's own productivity growth accounts "
                    "for. Reallocation is the rest: hours moving between industries with different output per hour.",
                    2, True, extra={"reallocation": "lp_reallocation"})),
        extra_rows={"reallocation": "Reallocation between industries"}, members=_private_nonfarm, item_block="output",
        diagram=("pnf_output_index", "pnf_hours", "pnf_lp_index"), to_survey=windows("lp_growth_pnf", "pnf_lp_index"),
        survey_note="The survey asks about the BLS's nonfarm business sector, which is close to these industries, "
                    "from fourth quarter to fourth quarter."),
    "tfp_growth": Outcome(
        "tfp_growth_pnf", "industries", (
            Measure("growth", "sector_tfp_growth", "Industry TFP growth", "% per year",
                    "Each industry's output growth beyond what its growth in capital and hours explains."),
            Measure("contribution", "sector_tfp_contribution", "Contribution", "pp",
                    "How many percentage points of TFP growth each industry accounts for. They add up to TFP growth.",
                    2, True)),
        members=_private_nonfarm, item_block="output", general_blocks=("capital",),
        diagram=("pnf_output_index", "pnf_hours", "pnf_tfp_index"), to_survey=windows("tfp_growth_pnf", "pnf_tfp_index"),
        survey_note="The survey's TFP counts an hour of more skilled work as more labor, so it grows a little more "
                    "slowly than this measure."),
    "labor_share_gdp": Outcome(
        "labor_share", "industries", (
            Measure("share", "in.lambda", "Industry labor share", "%",
                    "Each industry's compensation of employees as a share of its value added."),
            Measure("contribution", "sector_labor_share_contribution", "Contribution", "pp",
                    "Each industry's labor share times its share of GDP. They add up to the labor share.", 2)),
        general_blocks=("capital",), diagram=("nominal_gdp",),
        survey_note="The experts were asked about the nonfarm business sector's labor share, which counts part of "
                    "self-employment income as labor income. It is about 5 points higher than this measure."),
    **{f"jobs_{gid}": Outcome(
        f"jobs.{gid}", "occupations", (
            Measure("share", "occupation_employment_lf", "Share of the labor force", "pp",
                    "Each occupation group's employed as a share of the labor force. They add up to the total.", 2),),
        members=_job_group(gid), item_block="automation", general_blocks=("labor",),
        diagram=("employment", "labor_force"),
        survey_note="The experts were asked about three job categories defined by industry, not by occupation.")
       for gid in JOB_GROUPS},
}


def forecast(question, sim, rows=(), history=(), horizons=None):
    """A question id, one simulation summary (run_id, summary) and its run's rows -> the question's `detailed`
    field (module docstring). None when the simulation is older than the outcome: simulating it again adds it.
    history: the question's annual record [(date, value)]; its 2025 point restates the forecast for
    the survey's 2030 window. horizons: the question's dates, which must be the model's."""
    o = OUTCOMES[question]
    run_id, s = sim
    spec = M.load()
    r = _Reader(s)
    years = r.years[1:]
    if horizons is not None and list(horizons) != years:
        raise ValueError(f"the composed instrument's years {years} are not the question's {list(horizons)}")
    summaries = s["summaries"]
    ens = summaries.get("ensemble") or {}
    needed = {o.key, *o.diagram, *(m.key for m in o.measures), *(k for m in o.measures for k in m.extra.values())}
    missing = sorted(needed - set(ens.get(M.UNCONDITIONAL) or {}))
    if missing:
        print(f"{question}: the simulation of {run_id} has no {', '.join(missing)}: "
              f"simulate it again (python3 -m eeai simulate {run_id})")
        return None
    parts = spec[o.axis]
    shown = list(o.members(spec) if o.members else range(len(parts)))
    items = ([{"id": parts[k]["id"], "name": parts[k]["name"]} for k in shown]
             + [{"id": rid, "name": name, "extra": True} for rid, name in o.extra_rows.items()])

    def breakdown(per_scenario, full):
        """{scenario: {measure: [per part: [per date: a cell, or the median]]}}; an extra row a measure
        lacks is [None, ...]."""
        value = r.survey_cell if full else (lambda c: _num((r.survey_cell(c) or {}).get("p50")))
        out = {}
        for sc in r.scenarios:
            got = per_scenario.get(sc)
            if got:
                out[sc] = {m.id: [[value(c) for c in got[m.key][k][1:]] for k in shown]
                           + [[value(c) for c in got[m.extra[rid]][1:]] if rid in m.extra else [None] * len(years)
                              for rid in o.extra_rows]
                           for m in o.measures}
        return out

    per_item, general = _rationales(rows, o.item_block, {i["id"] for i in items}, o.general_blocks)
    return {
        "run_id": run_id, "date": s["run_date"], "synthetic": bool(s.get("synthetic")),
        "models": s["systems"], "skipped": s.get("skipped") or {}, "worlds": s["worlds"], "years": years,
        "axis": o.axis, "items": items,
        # How many industries and occupation groups the model has, for the diagram's boxes.
        "counts": {"industries": len(spec["industries"]), "occupations": len(spec["occupations"])},
        "measures": [{k: getattr(m, k) for k in ("id", "label", "unit", "about", "decimals", "signed")}
                     for m in o.measures],
        "ensemble": r.by_date(ens, o.key),
        "by_model": {label: r.by_date(summaries[label], o.key) for label in s["systems"]},
        "breakdown": {"ensemble": breakdown(ens, True),
                      "models": {label: breakdown(summaries[label], False) for label in s["systems"]}},
        # Medians, one per year with 2025 first.
        "diagram": {sc: {k: [_num(r.at(c, 50)) for c in by[k]] for k in o.diagram} for sc, by in ens.items()},
        "rationales": per_item, "general_rationales": general,
        "probabilities": s.get("probabilities") or {},
        "human": o.to_survey(r, ens, dict(history).get("2025-01-01")) if o.to_survey else None,
        "survey_note": o.survey_note,
    }
