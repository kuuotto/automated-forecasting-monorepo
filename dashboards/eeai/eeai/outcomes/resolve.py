"""What happened, from FRED: resolve each target against the first vintage with complete evidence."""
import json
import math
import os
import sys
import time
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode
from urllib.request import urlopen

from .. import config
from ..instruments.direct import questions as direct
from dashboard import resolutions


# annual_growth: growth in each single year through this one, then the average
# over the five years ending in the horizon year (2035 is 2031-2035).
SINGLE_YEARS_THROUGH = 2030

# Seconds before the second to fourth attempt at one FRED request.
RETRY_DELAYS = (2, 6, 18)
TRANSIENT_HTTP = {429, 500, 502, 503, 504}


def _in_year(rule, year):
    """A monthly or quarterly series' observation dates in one year, less the months never collected
    (`absent`: the CPS has no October 2025, so that year's average is over 11 months, as the BLS's is)."""
    months = range(1, 13) if rule.get("frequency", "monthly") == "monthly" else (1, 4, 7, 10)
    absent = set(rule.get("absent") or ())
    return [d for d in (f"{year}-{m:02d}-01" for m in months) if d not in absent]


def _first_year(year):
    """The year a growth rate to `year` starts from: the year before, then five years before after 2030."""
    return year - 1 if year <= SINGLE_YEARS_THROUGH else year - 5


def dates(rule, year):
    """The FRED observation dates a horizon year's outcome is computed from. rule: a resolution rule, or
    the name of its method (enough for a method that reads one observation a year)."""
    rule = {"method": rule} if isinstance(rule, str) else rule
    method = rule["method"]
    if method in ("january", "employment_share", "income_2023_dollars", "anchored_index"):
        return [f"{year}-01-01"]
    if method == "q4_five_year_growth":
        return [f"{y}-10-01" for y in range(year - 5, year)]
    if method == "five_year_growth":
        return [f"{y}-01-01" for y in range(year - 5, year)]
    if method == "annual_growth":
        first = year if year <= SINGLE_YEARS_THROUGH else year - 4
        return [f"{y}-01-01" for y in range(first, year + 1)]
    if method == "annual_ratio":
        return _in_year(rule, year)
    if method == "annual_index_growth":
        return _in_year(rule, _first_year(year)) + _in_year(rule, year)
    raise ValueError(f"Unknown resolution method {method}")


def history_dates(rule, year):
    """The observation dates a year's point on the chart is computed from. The
    same as the outcome's, except that a growth series charts every single year."""
    rule = {"method": rule} if isinstance(rule, str) else rule
    if rule["method"] == "annual_growth":
        return [f"{year}-01-01"]
    if rule["method"] == "annual_index_growth":
        return _in_year(rule, year - 1) + _in_year(rule, year)
    return dates(rule, year)


def fetch(series, periods, as_of, *, latest=False, since=None):
    from fri_forecaster import keys
    key = keys.value("FRED_API_KEY")
    if not key and os.environ.get("FRED_API_KEY_FILE"):
        key = Path(os.environ["FRED_API_KEY_FILE"]).read_text().strip()
    if not key:
        raise ValueError("Set FRED_API_KEY or FRED_API_KEY_FILE to read economic observations")
    query = urlencode(dict(series_id=series, api_key=key, file_type="json",
                           observation_start=periods[0], observation_end=periods[-1],
                           realtime_start=as_of if latest else (since or periods[0]), realtime_end=as_of))
    url = "https://api.stlouisfed.org/fred/series/observations?" + query
    # A refresh reads every series in turn and fails as a whole, so a brief FRED
    # fault gets a few spaced attempts. Messages never carry the URL: it holds the key.
    for delay in (*RETRY_DELAYS, None):
        try:
            with urlopen(url, timeout=30) as response:
                data = json.load(response)
            if len(data["observations"]) != int(data["count"]):
                raise ValueError("observation count mismatch")
            return data["observations"]
        except HTTPError as exc:
            exc.close()
            error = RuntimeError(f"FRED rejected {series} (HTTP {exc.code})")
            if exc.code not in TRANSIENT_HTTP:
                raise error from None
        except (OSError, HTTPException) as exc:
            # Includes timeouts and resets while reading, which are not URLErrors.
            reason = getattr(exc, "reason", None)
            reason = reason if isinstance(reason, BaseException) else exc
            error = RuntimeError(f"Cannot reach the FRED API for {series} ({type(reason).__name__})")
        except (ValueError, KeyError, TypeError) as exc:
            error = ValueError(f"Incomplete FRED response for {series} ({type(exc).__name__})")
        if delay is None:
            raise error from None
        print(f"{error}; retrying in {delay}s", file=sys.stderr, flush=True)
        time.sleep(delay)


def source_ids(rule):
    if rule["method"] == "employment_share":
        return [*rule["numerators"], rule["denominator"]]
    if rule["method"] == "annual_ratio":
        return [rule["numerator"], rule["denominator"]]
    if rule["method"] == "income_2023_dollars":
        return [rule["series"], rule["nominal"]]
    if rule.get("add"):
        return [rule["series"], rule["add"]]
    return [rule["series"]]


def input_dates(rule, source, periods):
    if rule["method"] == "anchored_index":
        return sorted(set([rule["anchor_date"], *periods]))
    if rule["method"] == "income_2023_dollars":
        if source == rule["nominal"]:
            return [rule["base_date"]]
        return sorted(set([rule["base_date"], *periods]))
    return periods


def calculate(rule, values, periods):
    method = rule["method"]
    if method == "employment_share":
        counts = [values[key][periods[0]] for key in rule["numerators"]]
        denominator = values[rule["denominator"]][periods[0]]
        if min(counts) < 0 or denominator <= 0:
            raise ValueError("Invalid employment or labor force count")
        return 100 * sum(counts) / denominator
    if method == "annual_ratio":
        # The ratio of the year's averages, as the BLS computes an annual rate from monthly levels.
        num, den = (sum(values[rule[k]][p] for p in periods) / len(periods) for k in ("numerator", "denominator"))
        if num < 0 or den <= 0:
            raise ValueError("Invalid level in an annual ratio")
        return 100 * num / den
    observation = values[rule["series"]]
    if method == "annual_index_growth":
        # The growth of the year's average index over the first year's, annualized.
        years = sorted({p[:4] for p in periods})
        first, last = years[0], years[-1]
        in_year = lambda year: [observation[p] for p in periods if p.startswith(year)]
        a, b = (sum(v) / len(v) for v in (in_year(first), in_year(last)))
        if a <= 0 or b <= 0:
            raise ValueError("Invalid index level")
        return 100 * ((b / a) ** (1 / (int(last) - int(first))) - 1)
    if method in ("five_year_growth", "q4_five_year_growth", "annual_growth"):
        # A second series' rate is added to each year's (TFP's labor composition contribution).
        added = values[rule["add"]] if rule.get("add") else {}
        rates = {p: observation[p] + added.get(p, 0.0) for p in periods}
        if min(rates.values()) < -100:
            raise ValueError("Invalid annual growth rate")
        # The average annual rate over the periods: one year's own rate (as published), or five compounded.
        if len(periods) == 1:
            return rates[periods[0]]
        return 100 * (math.prod(1 + rates[p] / 100 for p in periods) ** (1 / len(periods)) - 1)
    value = observation[periods[0]]
    if method == "anchored_index":
        return rule["anchor_percent"] * value / observation[rule["anchor_date"]]
    if method == "income_2023_dollars":
        # Rebasing cancels the release's dollar basis. In the base year the
        # real value in base-year dollars equals the nominal value.
        base = rule["base_date"]
        return value * values[rule["nominal"]][base] / observation[base]
    if method == "january":
        return value
    raise ValueError(f"Unknown method {method}")


def outcome_history(q, periods, evidence, as_of):
    rule = q["resolution"]
    required = {key: input_dates(rule, key, periods) for key in source_ids(rule)}
    rows = {key: [r for r in evidence[key] if r["date"] in dates and r["value"] != "."]
            for key, dates in required.items()}
    vintages = sorted({r["realtime_start"] for values in rows.values() for r in values})
    last_value = None
    for vintage in vintages:
        if vintage > as_of:
            break
        inputs = {key: {r["date"]: float(r["value"]) for r in values
                        if r["realtime_start"] <= vintage <= r["realtime_end"]}
                  for key, values in rows.items()}
        if any(inputs[key].keys() != set(dates) for key, dates in required.items()):
            continue
        if not all(math.isfinite(v) for values in inputs.values() for v in values.values()):
            raise ValueError("Nonfinite FRED observation")
        value = calculate(rule, inputs, periods)
        if not q["bounds"][0] <= value <= q["bounds"][1]:
            raise ValueError(f"Outcome outside question bounds: {value}")
        if last_value == value:
            continue
        last_value = value
        if len(inputs) == 1:
            key, = inputs
            yield dict(value=value, unit=q["unit"], vintage=vintage, inputs=inputs[key],
                       source="https://fred.stlouisfed.org/series/" + key)
        else:
            yield dict(value=value, unit=q["unit"], vintage=vintage, inputs=inputs,
                       sources=["https://fred.stlouisfed.org/series/" + key for key in inputs])


def outcome_for(q, periods, evidence, as_of):
    return next(outcome_history(q, periods, evidence, as_of), None)


def read_target(q, periods, day, reader=fetch, *, history=False):
    rule = q["resolution"]
    evidence = {key: reader(key, input_dates(rule, key, periods), day) for key in source_ids(rule)}
    records = outcome_history(q, periods, evidence, day)
    return list(records) if history else next(records, None)


class FredResolver:
    def __init__(self, reader=fetch):
        self.reader = reader

    def refresh(self, requests, *, as_of, after):
        day = as_of.isoformat()
        signatures = [[*r.target, r.rule] for r in requests]
        bookmark = after["day"] if after and signatures == after["targets"] else None
        if after and day < after["day"]:
            raise ValueError("Cannot rewind a refresh; use replay for historical inspection")
        # One extra day establishes the value immediately before the bookmark.
        # Otherwise FRED clips realtime_start and unchanged inputs look newly published.
        since = (date.fromisoformat(bookmark) - timedelta(days=1)).isoformat() if bookmark else None
        windows = {}
        for request in requests:
            periods = dates(request.rule, int(request.target.horizon))
            for key in source_ids(request.rule):
                windows.setdefault(key, set()).update(input_dates(request.rule, key, periods))
        options = {"since": since} if since else {}
        evidence = {key: self.reader(key, sorted(periods), day, **options) for key, periods in windows.items()}
        observations = []
        for request in requests:
            periods = dates(request.rule, int(request.target.horizon))
            for outcome in outcome_history(request.params, periods, evidence, day):
                vintage = outcome.pop("vintage")
                if bookmark and vintage < bookmark:
                    continue
                observations.append(resolutions.Observation(
                    request.target, vintage, vintage, outcome.pop("value"), outcome))
        return resolutions.RefreshBatch(observations, {"day": day, "targets": signatures})


def refresh(as_of=None, reader=fetch, path=None):
    from .manual_resolutions import ReviewedResolver

    as_of = as_of or datetime.now(timezone.utc).date()
    path = path or config.RESULTS / "resolutions.sqlite"
    doc = direct.load()
    questions = list(doc["questions"])
    if "scenarios" in doc:
        questions.append({"id": "ai_scenario", "resolver": "reviewed", "resolution": doc["scenarios"]["resolution"],
                          "horizons": [{"id": "2030"}]})
    requests = []
    for q in questions:
        rules = [q["resolution"], *q.get("previous_rules", {}).values()]
        for rule in rules:
            for horizon in q["horizons"]:
                year = horizon["id"]
                if date(int(year), 1, 1) <= as_of:
                    target = resolutions.Target(q["id"], year, rule["version"])
                    plugin = rule.get("resolver", q["resolver"])
                    requests.append(resolutions.Request(target, plugin, rule, dict(q, resolution=rule)))
    plugins = {"fred": FredResolver(reader), "reviewed": ReviewedResolver(config.RESULTS / "reviewed", doc)}
    resolutions.refresh(path, requests, plugins, as_of=as_of)
    return len(resolutions.snapshot(path))
