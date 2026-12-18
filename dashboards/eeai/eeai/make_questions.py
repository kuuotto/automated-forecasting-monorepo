#!/usr/bin/env python3
"""The human survey's questions: FRI's "Economic Effects of AI" expert survey, as data.

    python3 eeai/make_questions.py            # write the two files below
    python3 eeai/make_questions.py --check    # exit 1 if either would change

  instruments/human/surveys/2025-10/questions.json   what the human experts were asked
  outcomes/history.csv                               the past values the survey charted

Reads the survey as its authors wrote it (nothing else reads the documents):

  eeai/data/source/survey.md          the survey (the question stems)
  eeai/data/source/supplementary.md   the supplementary materials (each question's
                                      definition and resolution source)
  eeai/data/source/history.csv        the historical base-rate data the survey charts

The sources are FRI's internal documents and are not in the repository
(eeai/data/source/ is gitignored, like data/leap/); the two outputs are tracked,
and this script exits with a message when the sources are absent. Wording is
taken verbatim -- only the markdown is cleaned (escapes, images, links written
out, a lost superscript restored). What is NOT taken, by decision (2026-11-11):

  Part 2 (short-term forecasts) and Part 4 (policies)   their dates have passed
                                                        or are weeks away
  the "do not look up" knowledge quiz, the worldview    they measure the
  multiple-choice items, policy support, Part 5         respondent, not the world
  Change in Employment by Occupation                    its occupation subsets are
                                                        in a sheet outside the survey

The file holds the questions as the experts answered them: the survey's
wording and its dates (2030 and 2050) only. The human forecasts on the page
are answers to these.

Each instrument owns its question file. The direct instrument's
(instruments/direct/questions.json) is edited by hand: it started as this
survey with dates added, and since v5 most of its questions use the composed
instrument's definitions instead. Each names its survey question, if it has
one (`survey_question`).

Everything specific to this reading of the survey -- ids, units, which CSV
series is which question's history -- is the QUESTIONS table below.
"""
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "eeai" / "data" / "source"
HUMAN = "2025-10"
HUMAN_OUT = ROOT / "eeai" / "instruments" / "human" / "surveys" / HUMAN / "questions.json"
HISTORY_OUT = ROOT / "eeai" / "outcomes" / "history.csv"
TITLE = "Economic Effects of AI: an Expert Survey (Forecasting Research Institute)"
SCENARIOS = ["slow", "moderate", "rapid"]

# id, the survey's heading, the supplementary heading, the history series, the
# unit, sanity bounds for an answer, and how many decimals the page shows.
# `uncertainty` is the survey's tag: 10th and 90th percentiles are asked for
# the unconditional forecast and the rapid scenario. `fill` names what the
# stem's bracketed slot becomes when one survey question is three.
QUESTIONS = [
    dict(id="gdp",
         resolution={'version': 1, 'method': 'five_year_growth', 'series': 'A191RL1A225NBEA', 'vintage': 'first_complete'},
         category="Economic Activity", survey="Change in Gross Domestic Product",
         short="Real GDP growth", history="gdp", unit="% per year", bounds=(-100, 1000), decimals=1),
    dict(id="labor_productivity",
         resolution={'version': 1, 'method': 'q4_five_year_growth', 'series': 'PRS85006091', 'vintage': 'first_complete'},
         category="Economic Activity", survey="Change in Labor Productivity",
         short="Labor productivity growth", history="labor_productivity", unit="% per year", bounds=(-100, 1000), decimals=1),
    dict(id="tfp",
         resolution=dict(version=1, method="five_year_growth", series="MPU4910013", vintage="first_complete"),
         category="Economic Activity", survey="Change in Total Factor Productivity",
         short="Total factor productivity growth", history="tfp", unit="% per year", bounds=(-100, 1000), decimals=1),
    dict(id="lfpr",
         resolution=dict(version=1, method="january", series="CIVPART", vintage="first_complete"),
         category="Labor Markets", survey="Labor Force Participation Rate",
         short="Labor force participation", history="lfpr", unit="%", bounds=(0, 100), decimals=1),
    dict(id="unemployment",
         resolution={'version': 1, 'method': 'january', 'series': 'UNRATE', 'vintage': 'first_complete'},
         category="Labor Markets", survey="Unemployment Rate",
         short="Unemployment rate", history="unemployment", unit="%", bounds=(0, 100), decimals=1),
    dict(id="youth_unemployment",
         resolution=dict(version=1, method="january", series="LNS14000036", vintage="first_complete"),
         category="Labor Markets", survey="Youth Unemployment Rate",
         short="Youth unemployment rate (ages 20-24)", history="youth_unemployment", unit="%", bounds=(0, 100), decimals=1),
    dict(id="jobs_business_analytical",
         resolution=dict(version=1, method="employment_share",
         numerators=['USINFO', 'USFIRE', 'USPBS'], denominator="CLF16OV", vintage="first_complete"),
         category="Labor Markets", survey="Share of Job Categories",
         supplementary="Share of Business and Analytical Jobs", fill="business and analytical",
         title="Share of Business and Analytical Jobs", short="Business and analytical jobs",
         history="whitecollar", unit="% of labor force", bounds=(0, 100), decimals=1),
    dict(id="jobs_skilled_trade_industrial",
         resolution=dict(version=1, method="employment_share",
         numerators=['USGOOD'], denominator="CLF16OV", vintage="first_complete"),
         category="Labor Markets", survey="Share of Job Categories",
         supplementary="Share of Business and Analytical Jobs", fill="skilled trade and industrial",
         title="Share of Skilled Trade and Industrial Jobs", short="Skilled trade and industrial jobs",
         history="bluecollar", unit="% of labor force", bounds=(0, 100), decimals=1),
    dict(id="jobs_care_service",
         resolution=dict(version=1, method="employment_share",
         numerators=['USTPU', 'USEHS', 'USLAH', 'USSERV'], denominator="CLF16OV", vintage="first_complete"),
         category="Labor Markets", survey="Share of Job Categories",
         supplementary="Share of Business and Analytical Jobs", fill="care and service",
         title="Share of Care and Service Jobs", short="Care and service jobs",
         history="pinkcollar", unit="% of labor force", bounds=(0, 100), decimals=1),
    dict(id="wealth_inequality",
         resolution=dict(version=1, method="adjudicated", period="US top-decile share in the OWID series for the horizon year, following the survey chart."),
         category="Economic Inequality", survey="Wealth Inequality",
         short="Wealth share of the top 10%", history="wealth_inequality", unit="%", bounds=(0, 100), decimals=1),
    dict(id="labor_share",
         resolution={'version': 1, 'method': 'anchored_index', 'series': 'PRS85006173', 'anchor_date': '2023-01-01', 'anchor_percent': 54.95711044, 'vintage': 'first_complete'},
         category="Economic Inequality", survey="Labor Share",
         short="Labor share of output", history="labor_share", unit="%", bounds=(0, 100), decimals=1),
    dict(id="median_household_income",
         resolution={'version': 1, 'method': 'income_2023_dollars', 'series': 'MEHOINUSA672N', 'nominal': 'MEHOINUSA646N', 'base_date': '2023-01-01', 'vintage': 'first_complete'},
         category="Income and Well-Being", survey="Median Household Income",
         short="Real median household income", history="median_household_income", unit="2023 US$",
         bounds=(0, 1e8), decimals=0),
    dict(id="life_satisfaction",
         resolution=dict(version=1, method="adjudicated", period="US three-year Cantril average ending in the horizon year, published in the following report edition."),
         category="Income and Well-Being", survey="Life Satisfaction",
         short="Life satisfaction (0-10 ladder)", history="life_satisfaction", unit="Cantril ladder, 0-10",
         bounds=(0, 10), decimals=2),
    dict(id="work_hours_assisted",
         resolution=dict(version=1, method="adjudicated", period="Survey estimate for the beginning of the horizon year under the follow-up or FRI substitute-study criteria."),
         category="AI Adoption", survey="Work Hours Assisted by Generative AI",
         short="Work hours assisted by generative AI", history="work_hours_assisted", unit="% of work hours",
         bounds=(0, 100), decimals=1),
    dict(id="ai_electricity",
         resolution=dict(version=1, method="adjudicated", period="Full horizon calendar year, using credible reports or input from at least three experts as specified in details."),
         category="AI Adoption", survey="AI Electricity Consumption",
         short="AI share of electricity use", history="ai_electricity", unit="% of U.S. electricity",
         bounds=(0, 100), decimals=1),
]


def clean(text):
    """Markdown as exported from the survey document -> plain text, wording untouched."""
    text = re.sub(r"!\[\]\[image\d+\]", "", text)
    # The export flattened superscripts: "(GDP in 2030 / GDP in 2025)1/5", "(100% + 2.70%)2".
    text = re.sub(r"\\?\)1/5", ")^(1/5)", text)
    text = re.sub(r"%\)2(?=\s)", "%)^2", text)
    text = re.sub(r"\[([^\]\[]+)\]\((https?://[^)\s]+)\)", lambda m: f"{m.group(1)} ({m.group(2)})", text)
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!$=<>~|])", r"\1", text)
    text = re.sub(r"\*\*\*(.+?)\*\*\*|\*\*(.+?)\*\*", lambda m: m.group(1) or m.group(2), text, flags=re.S)
    text = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])", r"\1", text)
    text = re.sub(r"\[\^\d+\]", "", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"^ (?=\S)", "", text, flags=re.M)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def section(text, heading, level, end=None):
    """The body under the first heading of `level` whose text is `heading`
    (anchors such as {#details} ignored), up to the next heading of that level
    or above, or of `end`'s if given."""
    pat = re.compile(rf"^{'#' * level} +{re.escape(heading)}(?: +\\?\[[^\n]*)?(?: *\{{#[^}}]*\}})? *$", re.M)
    m = pat.search(text)
    if not m:
        raise SystemExit(f"heading not found: {'#' * level} {heading}")
    rest = text[m.end():]
    stop = re.search(rf"^#{{1,{end or level}}} ", rest, re.M)
    return rest[:stop.start()] if stop else rest


def details_of(supp_part3, heading):
    body = section(supp_part3, heading, 2)
    return clean(section(body, "Details", 3))


def stem_of(block):
    """A question's block -> (preamble, stem, [(horizon id, its wording)])."""
    lines = [ln.rstrip() for ln in block.strip().splitlines()]
    bullets = [clean(ln.lstrip("- ").strip()) for ln in lines if ln.startswith("- **")]
    bold = [i for i, ln in enumerate(lines) if ln.startswith("**")]
    if not bold:
        raise SystemExit(f"no question stem in: {block[:80]!r}")
    preamble = clean("\n".join(lines[:bold[0]]))
    stem = clean(lines[bold[0]])
    horizons = []
    for b in bullets:
        year = re.findall(r"(20\d\d)\?", b)
        if not year:
            raise SystemExit(f"no year in horizon: {b!r}")
        horizons.append((year[-1], b))
    if not horizons:
        # The date is in the stem itself ("... at the beginning of 2030?"): split it off.
        m = re.search(r"\s((?:the beginning of )?(20\d\d)\?)$", stem)
        if not m:
            raise SystemExit(f"no year in stem: {stem!r}")
        stem, horizons = stem[:m.start()], [(m.group(2), m.group(1))]
    return preamble, stem, horizons


def build():
    missing = [name for name in ("survey.md", "supplementary.md", "history.csv") if not (SOURCE / name).exists()]
    if missing:
        raise SystemExit(f"{', '.join(missing)} not at {SOURCE.relative_to(ROOT)}/ (the survey documents are internal "
                         "to FRI, not in the repository); the tracked question files stand")
    survey = (SOURCE / "survey.md").read_text(encoding="utf-8")
    supp = (SOURCE / "supplementary.md").read_text(encoding="utf-8")
    part3 = section(survey, "Part 3: Economic Outcomes Conditional on AI Progress", 2)
    supp3 = section(supp, "Economic Outcomes Conditional on AI Progress", 1)

    history = {}
    with open(SOURCE / "history.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        history.setdefault(r["target_variable_id"], []).append((r["date"], r["value"]))

    questions = []
    for q in QUESTIONS:
        heading = q["survey"]
        tags = re.search(rf"^#### +{re.escape(heading)} +\\\[([^\n]*?)\\\]", part3, re.M)
        if not tags:
            raise SystemExit(f"no tags on the survey's heading: {heading}")
        tags = [t.strip() for t in tags.group(1).split(";")]
        pre, stem, horizons = stem_of(section(part3, heading, 4))
        if q.get("fill"):
            slot = re.search(r"\[[^\]]*/[^\]]*\]", stem)
            stem = stem.replace(slot.group(0), q["fill"])
        if q["history"] not in history:
            raise SystemExit(f"no history series {q['history']!r} for {q['id']}")
        questions.append({
            "id": q["id"], "title": q.get("title") or heading, "short": q["short"], "category": q["category"],
            "unit": q["unit"], "bounds": list(q["bounds"]), "decimals": q["decimals"],
            "uncertainty": "uncertainty" in tags,
            "preamble": pre or None, "stem": stem,
            "horizons": [{"id": h, "text": text} for h, text in horizons],
            "details": details_of(supp3, q.get("supplementary") or heading),
            "history": q["history"],
            "resolver": "reviewed" if q["resolution"]["method"] == "adjudicated" else "fred",
            "resolution": q["resolution"],
        })

    human = {"survey": HUMAN, "title": TITLE, "scenarios": SCENARIOS, "questions": questions}
    hist_rows = sorted(((q["history"], d, v) for q in questions for d, v in history[q["history"]]),
                       key=lambda r: ([x["history"] for x in questions].index(r[0]), r[1]))
    hist = "series,date,value\n" + "".join(f"{s},{d},{v}\n" for s, d, v in hist_rows)
    return json.dumps(human, indent=1, ensure_ascii=False) + "\n", hist


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    human, hist = build()
    if "--check" in argv:
        stale = [str(p.relative_to(ROOT)) for p, want in ((HUMAN_OUT, human), (HISTORY_OUT, hist))
                 if not p.exists() or p.read_text(encoding="utf-8") != want]
        if stale:
            print(f"stale: {', '.join(stale)} (run eeai/make_questions.py)", file=sys.stderr)
            return 1
        return 0
    HUMAN_OUT.write_text(human, encoding="utf-8")
    HISTORY_OUT.write_text(hist, encoding="utf-8")
    print(f"{HUMAN_OUT.relative_to(ROOT)}: {len(json.loads(human)['questions'])} questions; "
          f"{HISTORY_OUT.relative_to(ROOT)}: {hist.count(chr(10)) - 1} points")
    return 0


if __name__ == "__main__":
    sys.exit(main())
