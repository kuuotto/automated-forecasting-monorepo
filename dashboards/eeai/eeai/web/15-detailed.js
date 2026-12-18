// Detailed forecasts: questions the page builds up from parts instead of
// asking for them directly. Each model forecasts the parts (every industry's
// real output and prices, every occupation group's unemployment, and so on),
// and the composed instrument (eeai/instruments/composed) computes the outcome
// from them: real GDP growth, the unemployment rate, participation, labor
// productivity, TFP, the labor share and the five job groups' shares. The
// question's `detailed` field (forecasts.py) holds the result. It is null until
// a composed run is published; the card then says it has no forecast yet.
//
// The card's chart and number show the detailed forecast (shown). Its dialog
// (detailedDialog) has five views: how the forecast is built (each part's
// forecast, with the models' reasoning, and a diagram of the computation), the
// forecasts, the direct forecast beside it, the human survey beside it, and
// the AI progress scenarios in full.

// The question as the card draws it. A card for a detailed forecast shows that forecast or none:
// the direct forecast is in the dialog.
function shown(q) {
  const d = q.detailed;
  if (q.basis !== "detailed") return q;
  if (!d) return { ...q, ensemble: {}, series: [], models: [] };
  return { ...q, ensemble: d.ensemble,
    series: [{ run_id: d.run_id, date: d.date, at: d.date + "T00:00:00Z", ensemble: d.ensemble, models: d.by_model }] };
}
// A date's name. A growth rate is for a single year to 2030, then the average over the five years
// ending in the date. A level is the year's average.
const periodName = (q, hz) => q.kind === "growth" && +hz > 2030 ? `${+hz - 4}–${hz}` : hz;
const horizonLabel = (q, hz) => q.period !== "year" ? `Beginning of ${hz}`
  : q.kind !== "growth" ? `Average over ${hz}` : +hz <= 2030 ? `Growth in ${hz}` : `Average, ${periodName(q, hz)}`;
// The parts an outcome is built from: [one, many].
const PARTS = { industries: ["industry", "industries"], occupations: ["occupation group", "occupation groups"] };
const partCount = d => d.items.filter(i => !i.extra).length;
function detailedTag(q) {
  const d = q.detailed;
  const title = d ? `Built up from forecasts for ${partCount(d)} ${PARTS[d.axis][1]}` : "Built up from forecasts of its parts";
  return h("span", { class: "tag", title }, "Detailed forecast");
}
const CONDITIONS = [UNCOND, ...SCEN];
const conditionOf = id => CONDITIONS.find(c => c.id === id);
const cellText = (q, c) => c?.p50 == null ? "–" : withRange(q, c.p50, c.p10, c.p90);
const noModelRun = () => h("p", { class: "empty" }, "No detailed forecast yet.");

function detailedDialog(q, opener) {
  const d = q.detailed;
  // What "How it's built" shows. The date (and, by clicking its line, the scenario) is picked on the chart above.
  const ds = { scen: d?.breakdown.ensemble.unconditional ? "unconditional" : "moderate", year: "2030",
               measure: d && (d.measures.find(m => m.id === "contribution") || d.measures[0]).id, item: null };
  // Outcomes score the forecast the card shows: the detailed one.
  const observed = outcomes(shown(q));
  forecastDialog.show(opener, q.category, q.short, [
    ["How it's built", body => d ? builtView(q, d, body, ds) : body.append(noModelRun())],
    ["Forecasts", body => d ? forecastTables(q, d, body) : body.append(noModelRun())],
    ["Direct forecast", body => directView(q, d, body)],
    ["Human forecasts", body => humanView(q, d, body)],
    ["Scenarios", body => scenarioText(d, body)],
    observed && ["Outcomes", body => body.append(observed)],
  ].filter(Boolean));
  document.getElementById("question-id").append(" ", detailedTag(q));
  if (!d) { dialogChart(shown(q)); return; }
  // The chart shows every date (not only the card's near or long term), the current forecast,
  // and the picked date shaded. A click picks the nearest date, and the scenario of a line clicked.
  const redrawChart = dialogChart(shown(q), () => ({ view: "now", term: "long", years: d.years, picked: ds.year, endValues: false,
    onPick: (year, series) => {
      ds.year = year;
      if (series && d.breakdown.ensemble[series]) ds.scen = series;
      redrawChart();
      const content = document.getElementById("question-content");
      if (content.querySelector(".bar-chart")) { content.replaceChildren(); builtView(q, d, content, ds); }
    } }));
}

// A row of buttons choosing one of `options` ([value, text]) for `key` of `ds`; picking one calls redraw.
function choose(ds, key, label, options, redraw) {
  return h("div", { class: "seg", role: "group", "aria-label": label }, h("span", { class: "lab" }, label),
    options.map(([value, text]) => h("button", { type: "button", "aria-pressed": String(ds[key] === value),
      onclick: ev => { ds[key] = value; for (const b of ev.currentTarget.parentNode.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b === ev.currentTarget)); redraw(); } }, text)));
}

// ── How it's built ──────────────────────────────────────────────────────────
// A measure's value as text: signed ("+0.43", "−0.12") where it is a part of a growth rate, and with
// its unit where fmt adds none ("+0.43 pp"). bare: without the unit. A measure is one of d.measures:
// {id, label, unit, about, decimals, signed}.
function measureText(m, v, bare) {
  if (v == null) return "–";
  const sign = v < 0 ? "−" : v > 0 && m.signed ? "+" : "";
  return sign + fmt(m, Math.abs(v), bare) + (!bare && m.unit === "pp" ? " pp" : "");
}
const measureOf = (d, ds) => d.measures.find(m => m.id === ds.measure);

// ds: the dialog's choices (detailedDialog), shared with its chart.
function builtView(q, d, body, ds) {
  const chart = h("div", { class: "bar-chart" }), flow = h("div"), general = h("div");
  const [one, many] = PARTS[d.axis], how = DIAGRAMS[diagramOf(q)];
  const redraw = () => { generalWhy(d, ds, general); partBars(q, d, ds, chart); diagram(q, d, ds, flow); };
  body.append(...[
    h("p", { class: "lede" }, `${how.forecast(partCount(d))} ${how.name[0].toUpperCase() + how.name.slice(1)} is computed from them in ${d.worlds.toLocaleString("en-US")} simulated economies per model and scenario.`),
    h("div", { class: "dialog-controls" },
      choose(ds, "scen", "Scenario", CONDITIONS.filter(c => d.breakdown.ensemble[c.id]).map(c => [c.id, c.label.replace(" progress", "")]), redraw),
      d.measures.length > 1 && choose(ds, "measure", "Show", d.measures.map(m => [m.id, m.label]), redraw),
      h("p", { class: "picked-period" }, "Period: ", h("b", {}, periodName(q, ds.year)),
        h("span", {}, " · click a date on the chart above to choose another"))),
    general,
    h("h3", {}, `Forecasts by ${one}`), chart,
    h("h3", {}, `From the ${many} to ${how.name}`), flow].filter(Boolean));
  redraw();
}

// The rationale blocks each model writes once per scenario, not per part.
const BLOCK_NAMES = { labor: "labor", capital: "capital and the labor share" };

// The reasoning the models wrote once per scenario (on labor, or on capital), above the bars.
function generalWhy(d, ds, box) {
  const scenarios = ds.scen === "unconditional" ? SCEN : [conditionOf(ds.scen)];
  const items = d.models.flatMap(label => scenarios.flatMap(sc =>
    Object.entries(d.general_rationales?.[label]?.[sc.id] || {}).map(([block, text]) => h("details", { class: "model-rationale" },
      h("summary", {}, label, scenarios.length > 1 && ` · ${sc.label}`, h("span", { class: "rationale-value" }, ` · on ${BLOCK_NAMES[block] || block}`)),
      h("p", {}, text)))));
  const blocks = [...new Set(d.models.flatMap(label => SCEN.flatMap(sc => Object.keys(d.general_rationales?.[label]?.[sc.id] || {}))))];
  box.replaceChildren(...(items.length ? [h("details", { class: "wording" },
    h("summary", {}, `Each model's reasoning on ${blocks.map(b => BLOCK_NAMES[b] || b).join(" and ")}`),
    h("p", { class: "note" }, "Written once per scenario, for every year and every part together."), ...items)] : []));
}

// The parts as horizontal bars from zero, largest first, and the extra rows (such as the
// unemployed with no occupation) after them: the ensemble's median, with its 80% range as a
// whisker. Clicking a part opens each model's reasoning for it right below its row; clicking
// it again closes it.
function partBars(q, d, ds, box) {
  const m = measureOf(d, ds), sc = conditionOf(ds.scen), yi = d.years.indexOf(ds.year), [, many] = PARTS[d.axis];
  const cells = d.breakdown.ensemble[ds.scen][ds.measure];
  const withWhy = Object.keys(d.rationales || {}).length > 0;
  const rows = d.items.map((item, k) => ({ item, k, c: cells[k][yi] })).filter(r => r.c);
  rows.sort((a, b) => (a.item.extra || 0) - (b.item.extra || 0) || b.c.p50 - a.c.p50);
  const values = rows.flatMap(r => [r.c.p10, r.c.p90, r.c.p50]).filter(v => v != null);
  const lo = Math.min(0, ...values), hi = Math.max(0, ...values), span = hi - lo || 1;
  const at = v => ((v - lo) / span * 100).toFixed(2) + "%";
  const tip = h("div", { class: "tip", hidden: "" });
  box.replaceChildren(
    h("p", { class: "note" }, `${m.about} Bars are the panel's median; whiskers its 80% prediction interval.`
      + (withWhy ? ` Click ${PARTS[d.axis][0] === "industry" ? "an industry" : "an occupation group"} to see each model's reasoning.` : "")),
    h("div", { class: "bars", role: "group", "aria-label": `${m.label} by ${PARTS[d.axis][0]}` },
      rows.map(({ item, c }) => {
        const open = item.id === ds.item, clickable = withWhy && !item.extra;
        const range = `${measureText(m, c.p10, true)} to ${measureText(m, c.p90)}`;
        const label = `${item.name}: ${measureText(m, c.p50)} (80% range ${range})`;
        const show = ev => {
          tip.replaceChildren(h("b", {}, item.name), tipRow("Median", measureText(m, c.p50)), tipRow("80% range", range));
          tip.hidden = false;
          const area = box.getBoundingClientRect(), row = ev.currentTarget.getBoundingClientRect();
          tip.style.left = Math.max(0, Math.min(area.width - tip.offsetWidth, row.left - area.left + row.width * 0.45)) + "px";
          tip.style.top = (row.bottom - area.top + 4) + "px";
        };
        const parts = [h("span", { class: "bar-name" }, item.name),
          h("span", { class: "bar-track" },
            h("i", { class: "bar-zero", style: `left: ${at(0)}` }),
            h("i", { class: "bar-fill" + (c.p50 < 0 ? " neg" : ""), style: `left: ${at(Math.min(0, c.p50))}; width: ${(Math.abs(c.p50) / span * 100).toFixed(2)}%; background: ${sc.color}` }),
            c.p10 != null && c.p90 != null && h("i", { class: "bar-range", style: `left: ${at(c.p10)}; width: calc(${at(c.p90)} - ${at(c.p10)})` })),
          h("span", { class: "bar-value mono" }, measureText(m, c.p50))];
        const hover = { onpointerenter: show, onpointerleave: () => { tip.hidden = true; } };
        if (!clickable) return h("div", { class: "bar-row static", role: "img", "aria-label": label, ...hover }, ...parts);
        return [h("button", { type: "button", class: "bar-row", "aria-expanded": String(open), "aria-label": label,
          ...hover, onfocus: show, onblur: () => { tip.hidden = true; },
          onclick: ev => {
            ds.item = open ? null : item.id;
            const top = ev.currentTarget.getBoundingClientRect().top;
            partBars(q, d, ds, box);
            // Keep the clicked row where it was, and focused, though a panel above it may have closed.
            const again = [...box.querySelectorAll(".bar-row")].find(b => b.dataset.item === item.id);
            again?.closest("#question-dialog")?.scrollBy(0, again.getBoundingClientRect().top - top);
            again?.focus({ preventScroll: true });
          }, "data-item": item.id }, ...parts),
          open && rationale(q, d, ds)];
      })),
    tip);
}

// Each model's reasoning for the chosen part (written once per scenario, for every year together).
function rationale(q, d, ds) {
  const k = d.items.findIndex(i => i.id === ds.item), m = measureOf(d, ds), yi = d.years.indexOf(ds.year);
  const scenarios = ds.scen === "unconditional" ? SCEN : [conditionOf(ds.scen)];
  const items = d.models.flatMap(label => scenarios.map(sc => {
    const text = d.rationales[label]?.[sc.id]?.[ds.item];
    const median = d.breakdown.models[label]?.[sc.id]?.[ds.measure]?.[k]?.[yi];
    return text && h("details", { class: "model-rationale" },
      h("summary", {}, label, scenarios.length > 1 && ` · ${sc.label}`,
        median != null && h("span", { class: "mono rationale-value" }, ` ${measureText(m, median)} in ${periodName(q, ds.year)}`)),
      h("p", {}, text));
  })).filter(Boolean);
  if (items[0]) items[0].open = true;
  const about = d.axis === "industries" ? "this industry's output, prices and productivity"
    : "how AI changes the work of this occupation group";
  return h("div", { class: "why", role: "region", "aria-label": `Why: ${d.items[k].name}` },
    h("p", { class: "note" }, `Each model's reasoning on ${about}, written once per scenario for every year.`
      + (scenarios.length > 1 ? " The unconditional forecast mixes the three scenarios by each model's probabilities." : "")),
    ...(items.length ? items : [h("p", {}, "No reasoning recorded for this part.")]));
}

// ── The diagrams ────────────────────────────────────────────────────────────
// Each diagram is the computation from the models' forecasts to the outcome, left to right. Each
// computed box has an equation: a label, the equation as MathML (every current browser draws it
// natively, so no library is needed), and the boxes it uses, which the diagram highlights while
// the equation is shown. A few helpers keep the equations readable. v("Q", "i,t") is Q with the
// subscript i,t.
const mathTokens = s => s.split(/([,−∈])/).filter(Boolean).map(t =>
  /^[,−∈]$/.test(t) ? `<mo>${t}</mo>` : /^\d+$/.test(t) ? `<mn>${t}</mn>` : `<mi>${t}</mi>`).join("");
const v = (name, sub) => sub ? `<msub><mi>${name}</mi><mrow>${mathTokens(sub)}</mrow></msub>` : `<mi>${name}</mi>`;
const mo = x => `<mo>${x}</mo>`;
const frac = (top, bottom) => `<mfrac><mrow>${top}</mrow><mrow>${bottom}</mrow></mfrac>`;
const sum = (index, body) => `<munder><mo>∑</mo><mrow>${mathTokens(index)}</mrow></munder><mrow>${body}</mrow>`;
const ratio = (top, bottom) => `<mrow>${top}<mo>/</mo>${bottom}</mrow>`;    // inside a fraction, where a stacked one is tiny
const paren = x => `${mo("(")}${x}${mo(")")}`;
const ln = x => `<mi>ln</mi><mo>&#x2061;</mo>${paren(x)}`;
// A growth rate since the previous date, annualized: (X_t / X_t−Δ)^(1/Δ) − 1. pre: "i," for an industry's.
const annualRate = (name, pre = "") => `<msup><mrow>${paren(frac(v(name, pre + "t"), v(name, pre + "t−Δ")))}</mrow>`
  + `${ratio("<mn>1</mn>", "<mi>Δ</mi>")}</msup>${mo("−")}<mn>1</mn>`;
// An industry's change since the previous date, in logs.
const logStep = (name, pre = "i,") => ln(ratio(v(name, pre + "t"), v(name, pre + "t−Δ")));
const avgShare = `${v("w̄", "i,t")}`;
const DELTA = " Δ is the years since the previous date: 1 to 2030, then 5.";
const industryValue = `${v("N", "i,2025")}${mo("·")}${v("Q", "i,t")}${mo("·")}${v("P", "i,t")}`;
const industryHours = `${v("H", "i,2025")}${mo("·")}${frac(v("Q", "i,t"), v("π", "i,t"))}`;
const fisher = set => `${frac(v("G", "t"), v("G", "t−Δ"))}${mo("=")}<msqrt>${frac(
  sum(set, v("w", "i,t−Δ") + mo("·") + ratio(v("Q", "i,t"), v("Q", "i,t−Δ"))),
  sum(set, v("w", "i,t") + mo("·") + ratio(v("Q", "i,t−Δ"), v("Q", "i,t"))))}</msqrt>`;
const share = set => ({ uses: ["Q", "P", "N0"],
  label: set === "i" ? "Each industry's share of nominal GDP: its nominal value added (its 2025 value moved by its real output and its price) over the sum across industries."
    : "Each industry's share of the private nonfarm industries' nominal value added: its 2025 value moved by its real output and its price, over the sum across those industries.",
  math: `${v("w", "i,t")}${mo("=")}${frac(v("N", "i,t"), sum(set === "i" ? "j" : "j∈B", v("N", "j,t")))}<mo>,</mo><mspace width="1.5em"></mspace>`
    + `${v("N", "i,t")}${mo("=")}${industryValue}` });
// The share-weighted parts of a log growth rate, scaled by k so they add up to the rate itself.
const scaledPart = (inner, uses, label) => ({ uses,
  label: label + " w̄ is the industry's share, averaged over the start and the end of the period. k scales the parts so they add up to the growth rate itself, not to its logarithm." + DELTA,
  math: `${v("c", "i,t")}${mo("=")}${v("k", "t")}${mo("·")}${avgShare}${mo("·")}${frac(inner, "<mi>Δ</mi>")}` });

// The labor market's computation, shared by unemployment, participation and the job groups.
const LABOR_EQUATIONS = {
  Ei: { uses: ["Q", "pi", "h"],
    label: "Each industry's employment: its hours (its 2025 hours, moved by its real output over its productivity) divided by hours per worker.",
    math: `${v("E", "i,t")}${mo("=")}${frac(industryHours, v("h", "i,t"))}` },
  Eo: { uses: ["Ei", "sigma"],
    label: "Each occupation group's employment: each industry's employment times the share of its workers in the group, summed over industries.",
    math: `${v("E", "o,t")}${mo("=")}${sum("i", v("E", "i,t") + mo("·") + v("σ", "i,o,t"))}` },
  Uo: { uses: ["Eo", "u"],
    label: "Each occupation group's unemployed: its unemployment rate is the unemployed over the group's employed and unemployed.",
    math: `${v("U", "o,t")}${mo("=")}${v("E", "o,t")}${mo("·")}${frac(v("u", "o,t"), `<mn>1</mn>${mo("−")}${v("u", "o,t")}`)}` },
  E: { uses: ["Ei"], label: "Employment: the sum of the industries' employment.", math: `${v("E", "t")}${mo("=")}${sum("i", v("E", "i,t"))}` },
  L: { uses: ["E", "Uo", "n"],
    label: "The labor force: the employed and the unemployed in every occupation group, plus the unemployed with no previous occupation, who are the share n of the labor force.",
    math: `${v("L", "t")}${mo("=")}${frac(`${v("E", "t")}${mo("+")}${sum("o", v("U", "o,t"))}`, `<mn>1</mn>${mo("−")}${v("n", "t")}`)}` },
};
const laborInputs = n => [
  ["Q", "input", "Q", "Real value added", `${n.industries} industries`, "index, 2025 = 1"],
  ["pi", "input", "π", "Labor productivity", `${n.industries} industries`, "index, 2025 = 1"],
  ["h", "input", "h", "Hours per worker", `${n.industries} industries`, "hours per year"],
];
const groupsInputs = n => [
  ["sigma", "input", "σ", "Occupation mix", `${n.industries} industries`, "share of each industry's workers"],
  ["u", "input", "u", "Unemployment rate", `${n.occupations} groups`, "%"],
  ["n", "input", "n", "Unemployed with no previous occupation", "", "% of the labor force"],
];
const millions = (med, key) => fmt({ unit: "", decimals: 1 }, med(key));

// The diagram of each outcome, keyed by diagramOf(q):
//   name      the outcome, in a sentence ("GDP growth")
//   forecast  n -> what each model forecasts, in a sentence; n is the number of parts
//   about     the note above the diagram, before the medians' date and scenario
//   columns   (q, d, ds, at, n) -> [[heading, [box]]], the columns before the outcome's. A box is
//             [id, kind, symbol, name, value, unit]; at(key) is the panel's median of one of the
//             diagram's totals at the picked date; n is the number of industries and occupation groups
//   outcome   q -> [id, symbol, name] of the outcome's box
//   equations {box id: {uses, label, math}}
const DIAGRAMS = {
  gdp_growth: {
    name: "GDP growth",
    forecast: n => `Each model forecasts the real output and prices of ${n} industries.`,
    about: "Real GDP grows as the industries' real output grows, each weighted by its share of the economy's value; the shares move with each industry's prices.",
    columns: (q, d, ds, at, n) => [
      ["Forecast by each model", [
        ["Q", "input", "Q", "Real value added", `${n.industries} industries`, "index, 2025 = 1"],
        ["P", "input", "P", "Price of value added", `${n.industries} industries`, "index, 2025 = 1"],
        ["N0", "input", "N₂₀₂₅", "Value added in 2025", `${n.industries} industries`, "US$ billions"]]],
      ["Computed", [
        ["gi", "computed", "gᵢ", "Industry growth", `${n.industries} industries`, "% per year"],
        ["w", "computed", "w", "Share of nominal GDP", `${n.industries} industries`],
        ["c", "computed", "c", "Contribution to GDP growth", `${n.industries} industries`, "percentage points"],
        ["N", "computed", "N", "Nominal GDP", fmt({ unit: "US$", decimals: 1 }, at("nominal_gdp")), "US$ trillions"],
        ["G", "computed", "G", "Real GDP", fmt({ unit: "", decimals: 3 }, at("gdp_index")), "index, 2025 = 1"]]],
    ],
    outcome: q => ["g", "g", "Real GDP growth"],
    equations: {
      w: share("i"),
      gi: { uses: ["Q"], label: "Each industry's growth: the average annual growth of its real value added since the previous date." + DELTA,
        math: `${v("g", "i,t")}${mo("=")}${annualRate("Q", "i,")}` },
      c: { uses: ["gi", "w"],
        label: "Each industry's contribution to GDP growth: its growth times its share of nominal GDP, averaged over the start and the end of the period. The contributions add up to about real GDP growth (not exactly, since real GDP is chained).",
        math: `${v("c", "i,t")}${mo("=")}${v("g", "i,t")}${mo("·")}${frac(`${v("w", "i,t−Δ")}${mo("+")}${v("w", "i,t")}`, "<mn>2</mn>")}` },
      N: { uses: ["Q", "P", "N0"], label: "Nominal GDP: the sum of the industries' nominal value added.",
        math: `${v("N", "t")}${mo("=")}${sum("i", industryValue)}` },
      G: { uses: ["w", "Q"],
        label: "Real GDP, chained from date to date (a Fisher index): each industry's real output growth, weighted by its share at the start of the step and at its end.",
        math: fisher("i") },
      g: { uses: ["G"], label: "Real GDP growth, the average annual rate since the previous date." + DELTA,
        math: `${v("g", "t")}${mo("=")}${annualRate("G")}` },
    },
  },
  unemployment_rate: {
    name: "the unemployment rate",
    forecast: n => `Each model forecasts the unemployment rate of ${n} occupation groups, and each industry's output, productivity, hours and mix of occupations, which give each group's employment.`,
    about: "The unemployed are counted occupation group by occupation group, from each group's employment and unemployment rate, plus those with no previous occupation.",
    columns: (q, d, ds, at, n) => [
      ["Forecast by each model", [...laborInputs(n), ...groupsInputs(n)]],
      ["Computed", [
        ["Ei", "computed", "Eᵢ", "Employment by industry", `${n.industries} industries`, "millions"],
        ["Eo", "computed", "Eₒ", "Employment by occupation group", `${n.occupations} groups`, "millions"],
        ["Uo", "computed", "Uₒ", "Unemployed by occupation group", `${n.occupations} groups`, "millions"],
        ["E", "computed", "E", "Employment", millions(at, "employment"), "millions"],
        ["L", "computed", "L", "Labor force", millions(at, "labor_force"), "millions"],
        ["c", "computed", "cₒ", "Unemployed as a share of the labor force", `${n.occupations} groups`, "percentage points"]]],
    ],
    outcome: q => ["U", "U", "Unemployment rate"],
    equations: { ...LABOR_EQUATIONS,
      c: { uses: ["Uo", "L"], label: "Each occupation group's unemployed as a share of the whole labor force: the bars above.",
        math: `${v("c", "o,t")}${mo("=")}${frac(v("U", "o,t"), v("L", "t"))}` },
      U: { uses: ["c", "n", "E", "L"],
        label: "The unemployment rate: the share of the labor force not employed. It is the occupation groups' shares plus the unemployed with no previous occupation.",
        math: `${v("U", "t")}${mo("=")}<mn>1</mn>${mo("−")}${frac(v("E", "t"), v("L", "t"))}${mo("=")}${sum("o", v("c", "o,t"))}${mo("+")}${v("n", "t")}` },
    },
  },
  participation_rate: {
    name: "the participation rate",
    forecast: n => `Each model forecasts the output, productivity and hours per worker of ${n} industries, which give each industry's employment, and the population and the unemployment rates.`,
    about: "The labor force is the employed and the unemployed. Employment comes from each industry's output, productivity and hours per worker.",
    columns: (q, d, ds, at, n) => [
      ["Forecast by each model", [...laborInputs(n), ...groupsInputs(n),
        ["Pop", "input", "Pop", "Population aged 16 and over", millions(at, "in.Pop"), "millions"]]],
      ["Computed", [
        ["Ei", "computed", "Eᵢ", "Employment by industry", `${n.industries} industries`, "millions"],
        ["Eo", "computed", "Eₒ", "Employment by occupation group", `${n.occupations} groups`, "millions"],
        ["Uo", "computed", "Uₒ", "Unemployed by occupation group", `${n.occupations} groups`, "millions"],
        ["E", "computed", "E", "Employment", millions(at, "employment"), "millions"],
        ["L", "computed", "L", "Labor force", millions(at, "labor_force"), "millions"],
        ["s", "computed", "sᵢ", "Employed as a share of the population", `${n.industries} industries`, "percentage points"]]],
    ],
    outcome: q => ["R", "R", "Participation rate"],
    equations: { ...LABOR_EQUATIONS,
      s: { uses: ["Ei", "Pop"], label: "Each industry's employed as a share of the population: the bars above.",
        math: `${v("s", "i,t")}${mo("=")}${frac(v("E", "i,t"), v("Pop", "t"))}` },
      R: { uses: ["L", "Pop", "s"],
        label: "The participation rate: the labor force over the population. It is the industries' shares plus the unemployed's.",
        math: `${v("R", "t")}${mo("=")}${frac(v("L", "t"), v("Pop", "t"))}${mo("=")}${sum("i", v("s", "i,t"))}${mo("+")}${frac(`${v("L", "t")}${mo("−")}${v("E", "t")}`, v("Pop", "t"))}` },
    },
  },
  labor_productivity_growth: {
    name: "productivity growth",
    forecast: n => `Each model forecasts the real output, prices and productivity of ${n} private nonfarm industries: every industry except agriculture and government.`,
    about: "Labor productivity is real output per hour worked, over the private nonfarm industries.",
    columns: (q, d, ds, at, n) => [
      ["Forecast by each model", [
        ["Q", "input", "Q", "Real value added", `${n.industries} industries`, "index, 2025 = 1"],
        ["P", "input", "P", "Price of value added", `${n.industries} industries`, "index, 2025 = 1"],
        ["pi", "input", "π", "Labor productivity", `${n.industries} industries`, "index, 2025 = 1"],
        ["N0", "input", "N₂₀₂₅", "Value added in 2025", `${n.industries} industries`, "US$ billions"],
        ["H0", "input", "H₂₀₂₅", "Hours worked in 2025", `${n.industries} industries`, "millions of hours"]]],
      ["Computed", [
        ["w", "computed", "w", "Share of value added", `${n.industries} industries`],
        ["c", "computed", "c", "Contribution", `${n.industries} industries`, "percentage points"],
        ["G", "computed", "G", "Real output", fmt({ unit: "", decimals: 3 }, at("pnf_output_index")), "index, 2025 = 1"],
        ["H", "computed", "H", "Hours worked", fmt({ unit: "", decimals: 1 }, at("pnf_hours") / 1000), "billions of hours"],
        ["LP", "computed", "LP", "Labor productivity", fmt({ unit: "", decimals: 3 }, at("pnf_lp_index")), "index, 2025 = 1"],
        ["re", "computed", "r", "Reallocation", "", "percentage points"]]],
    ],
    outcome: q => ["g", "g", "Labor productivity growth"],
    equations: {
      w: share("B"),
      c: scaledPart(logStep("π"), ["pi", "w"], "Each industry's contribution: its own productivity growth, in logs, weighted by its share."),
      G: { uses: ["w", "Q"], label: "Real output of the private nonfarm industries (B), chained from date to date like real GDP.",
        math: fisher("i∈B") },
      H: { uses: ["Q", "pi", "H0"], label: "Hours worked: each industry's 2025 hours, moved by its real output over its productivity.",
        math: `${v("H", "t")}${mo("=")}${sum("i∈B", industryHours)}` },
      LP: { uses: ["G", "H"], label: "Labor productivity: real output per hour, relative to 2025.",
        math: `${v("LP", "t")}${mo("=")}${frac(v("G", "t"), ratio(v("H", "t"), v("H", "2025")))}` },
      re: { uses: ["g", "c"], label: "Reallocation: the rest of productivity growth, from hours moving between industries with different output per hour.",
        math: `${v("r", "t")}${mo("=")}${v("g", "t")}${mo("−")}${sum("i∈B", v("c", "i,t"))}` },
      g: { uses: ["LP"], label: "Labor productivity growth, the average annual rate since the previous date." + DELTA,
        math: `${v("g", "t")}${mo("=")}${annualRate("LP")}` },
    },
  },
  tfp_growth: {
    name: "TFP growth",
    forecast: n => `Each model forecasts the real output, prices, productivity, capital and labor share of ${n} private nonfarm industries: every industry except agriculture and government.`,
    about: "Total factor productivity (TFP) grows when output grows more than capital and hours worked explain, over the private nonfarm industries.",
    columns: (q, d, ds, at, n) => [
      ["Forecast by each model", [
        ["Q", "input", "Q", "Real value added", `${n.industries} industries`, "index, 2025 = 1"],
        ["P", "input", "P", "Price of value added", `${n.industries} industries`, "index, 2025 = 1"],
        ["pi", "input", "π", "Labor productivity", `${n.industries} industries`, "index, 2025 = 1"],
        ["K", "input", "K", "Capital input", `${n.industries} industries`, "index, 2025 = 1"],
        ["lam", "input", "λ", "Labor share", `${n.industries} industries`, "% of value added"],
        ["N0", "input", "N₂₀₂₅", "Value added in 2025", `${n.industries} industries`, "US$ billions"]]],
      ["Computed", [
        ["a", "computed", "aᵢ", "Industry TFP growth", `${n.industries} industries`, "% per year"],
        ["w", "computed", "w", "Share of value added", `${n.industries} industries`],
        ["c", "computed", "c", "Contribution", `${n.industries} industries`, "percentage points"],
        ["A", "computed", "A", "TFP", fmt({ unit: "", decimals: 3 }, at("pnf_tfp_index")), "index, 2025 = 1"]]],
    ],
    outcome: q => ["g", "g", "TFP growth"],
    equations: {
      w: share("B"),
      a: { uses: ["Q", "K", "pi", "lam"],
        label: "Each industry's TFP growth, in logs: its output growth less the growth of its capital and of its hours, each weighted by its share of costs. λ̄ is the industry's labor share, averaged over the period. Its hours are its 2025 hours, moved by its real output over its productivity.",
        math: `${v("a", "i,t")}${mo("=")}${logStep("Q")}${mo("−")}${paren(`<mn>1</mn>${mo("−")}${v("λ̄", "i,t")}`)}${logStep("K")}${mo("−")}${v("λ̄", "i,t")}${logStep("H")}` },
      c: scaledPart(v("a", "i,t"), ["a", "w"], "Each industry's contribution: its TFP growth, in logs, weighted by its share."),
      A: { uses: ["a", "w"], label: "TFP: each industry's TFP growth, weighted by its share. The contributions add up to its growth with nothing left over.",
        math: `${logStep("A", "")}${mo("=")}${sum("i∈B", avgShare + mo("·") + v("a", "i,t"))}` },
      g: { uses: ["A"], label: "TFP growth, the average annual rate since the previous date." + DELTA,
        math: `${v("g", "t")}${mo("=")}${annualRate("A")}` },
    },
  },
  labor_share_gdp: {
    name: "the labor share",
    forecast: n => `Each model forecasts the labor share, real output and prices of ${n} industries.`,
    about: "The labor share is compensation of employees over GDP: each industry's labor share, weighted by its share of GDP.",
    columns: (q, d, ds, at, n) => [
      ["Forecast by each model", [
        ["lam", "input", "λᵢ", "Industry labor share", `${n.industries} industries`, "% of value added"],
        ["Q", "input", "Q", "Real value added", `${n.industries} industries`, "index, 2025 = 1"],
        ["P", "input", "P", "Price of value added", `${n.industries} industries`, "index, 2025 = 1"],
        ["N0", "input", "N₂₀₂₅", "Value added in 2025", `${n.industries} industries`, "US$ billions"]]],
      ["Computed", [
        ["w", "computed", "w", "Share of nominal GDP", `${n.industries} industries`],
        ["N", "computed", "N", "Nominal GDP", fmt({ unit: "US$", decimals: 1 }, at("nominal_gdp")), "US$ trillions"],
        ["c", "computed", "c", "Contribution", `${n.industries} industries`, "percentage points"]]],
    ],
    outcome: q => ["S", "λ", "Labor share"],
    equations: {
      w: share("i"),
      N: { uses: ["Q", "P", "N0"], label: "Nominal GDP: the sum of the industries' nominal value added.",
        math: `${v("N", "t")}${mo("=")}${sum("i", industryValue)}` },
      c: { uses: ["w", "lam"], label: "Each industry's contribution: its labor share times its share of GDP.",
        math: `${v("c", "i,t")}${mo("=")}${v("w", "i,t")}${mo("·")}${v("λ", "i,t")}` },
      S: { uses: ["c"], label: "The labor share: compensation of employees over GDP, the sum of the contributions.",
        math: `${v("λ", "t")}${mo("=")}${sum("i", v("c", "i,t"))}` },
    },
  },
  jobs: {
    name: "the group's share",
    forecast: n => `Each model forecasts each industry's output, productivity, hours and mix of occupations, which give the employment of the group's ${n} occupation groups.`,
    about: "Each occupation group's employment comes from each industry's employment and the share of its workers in the group.",
    columns: (q, d, ds, at, n) => [
      ["Forecast by each model", [...laborInputs(n), ...groupsInputs(n)]],
      ["Computed", [
        ["Ei", "computed", "Eᵢ", "Employment by industry", `${n.industries} industries`, "millions"],
        ["Eo", "computed", "Eₒ", "Employment by occupation group", `${n.occupations} groups`, "millions"],
        ["Uo", "computed", "Uₒ", "Unemployed by occupation group", `${n.occupations} groups`, "millions"],
        ["E", "computed", "E", "Employment", millions(at, "employment"), "millions"],
        ["L", "computed", "L", "Labor force", millions(at, "labor_force"), "millions"],
        ["s", "computed", "sₒ", "Employed as a share of the labor force", `${partCount(d)} groups`, "percentage points"]]],
    ],
    outcome: q => ["J", "J", q.short],
    equations: { ...LABOR_EQUATIONS,
      s: { uses: ["Eo", "L"], label: "Each occupation group's employed as a share of the labor force: the bars above.",
        math: `${v("s", "o,t")}${mo("=")}${frac(v("E", "o,t"), v("L", "t"))}` },
      J: { uses: ["s"], label: "The group's share of the labor force: the sum over its occupation groups (J).",
        math: `${v("J", "t")}${mo("=")}${sum("o∈J", v("s", "o,t"))}` },
    },
  },
};
const diagramOf = q => q.id.startsWith("jobs_") ? "jobs" : q.id;

function diagram(q, d, ds, box) {
  const yi = d.years.indexOf(ds.year), med = d.diagram[ds.scen] || {}, how = DIAGRAMS[diagramOf(q)];
  // Medians, one per year with 2025 first.
  const at = key => med[key]?.[yi + 1];
  // The number of industries the boxes show: the outcome's own, where it covers only some.
  const n = { ...d.counts, ...(d.axis === "industries" && { industries: partCount(d) }) };
  const hint = () => h("p", { class: "eq-hint" }, "Select a variable to see its equation.");
  const eq = h("div", { class: "eq", "aria-live": "polite" }, hint());
  // Show a box's equation below the diagram and mark the boxes it uses; null puts the hint back.
  const explain = id => {
    const e = how.equations[id];
    for (const el of box.querySelectorAll(".node")) {
      el.classList.toggle("active", el.dataset.node === id);
      el.classList.toggle("uses", !!e?.uses.includes(el.dataset.node));
    }
    if (!e) { eq.replaceChildren(hint()); return; }
    const math = document.createElement("div");
    math.innerHTML = `<math display="block">${e.math}</math>`;
    eq.replaceChildren(h("p", {}, e.label), math.firstElementChild);
  };
  // A box with an equation shows it while the pointer is over it or it has focus. A tap shows
  // it too, and it stays until another box is tapped (a touch "leaves" as soon as it lifts).
  const node = ([id, kind, sym, name, value, unit]) => h("div", { class: `node ${kind}`, "data-node": id,
    ...(how.equations[id] && { tabindex: 0, role: "button", "aria-label": `${name}: show its equation`,
      onpointerenter: () => explain(id), onfocus: () => explain(id), onclick: () => explain(id),
      onpointerleave: ev => { if (ev.pointerType !== "touch") explain(null); }, onblur: () => explain(null) }) },
    h("div", { class: "node-name" }, sym && h("span", { class: "sym" }, sym), name),
    value && h("div", { class: "node-value mono" }, value), unit && h("div", { class: "node-unit" }, unit));
  // The outcome's box shows the forecast itself.
  const [id, sym, name] = how.outcome(q);
  const columns = [...how.columns(q, d, ds, at, n),
    ["Outcome", [[id, "outcome", sym, name, fmt(q, d.ensemble[ds.year]?.[ds.scen]?.p50), horizonLabel(q, ds.year)]]]];
  box.replaceChildren(
    h("p", { class: "note" }, `${how.about} Panel medians, ${conditionOf(ds.scen).label.toLowerCase()}, ${periodName(q, ds.year)}. Each box is a median, so the boxes need not combine exactly; the equations hold in each simulated economy.`),
    h("div", { class: "flow", role: "group", "aria-label": `How ${how.name} is computed` },
      columns.map(([head, boxes]) => h("div", { class: "flow-col" }, h("div", { class: "flow-head" }, head), boxes.map(node)))),
    eq);
}

// ── Forecasts ───────────────────────────────────────────────────────────────
function forecastTables(q, d, body) {
  const head = h("thead", {}, h("tr", {}, h("th", {}, "Date"), CONDITIONS.map(c => h("th", {}, c.label.replace(" progress", "")))));
  const group = (title, by, bold) => h("tbody", {},
    h("tr", { class: "source-group" }, h("th", { colspan: 5, scope: "rowgroup" }, title)),
    d.years.map(y => h("tr", {}, h("td", {}, bold ? h("b", {}, periodName(q, y)) : periodName(q, y)),
      CONDITIONS.map(c => h("td", { class: "mono" }, cellText(q, by[y]?.[c.id]))))));
  body.append(h("p", { class: "note" }, `${q.short}, ${q.unit}: the median and, in brackets, the 80% range. Run of ${formatRunDate(d.date)}.`),
    h("div", { class: "scroll" }, h("table", { class: "tv" }, head, group("Model panel", d.ensemble, true),
      d.models.map(label => group(label, d.by_model[label] || {})))));
}

// ── Direct forecast ─────────────────────────────────────────────────────────
function directView(q, d, body) {
  const ds = { scen: "unconditional" };
  const out = h("div"), how = DIAGRAMS[diagramOf(q)];
  const draw = () => {
    const rows = q.horizons.map(z => ({ z, built: d?.ensemble[z.id]?.[ds.scen], direct: q.ensemble[z.id]?.[ds.scen] }));
    out.replaceChildren(compareChart(q, d, rows, conditionOf(ds.scen)),
      h("div", { class: "scroll" }, h("table", { class: "tv" },
        h("thead", {}, h("tr", {}, h("th", {}, "Date"), h("th", {}, "Detailed"), h("th", {}, "Direct"), h("th", {}, "Detailed − direct"))),
        h("tbody", {}, rows.map(({ z, built, direct }) => h("tr", {}, h("td", {}, periodName(q, z.id)),
          h("td", { class: "mono" }, cellText(q, built)), h("td", { class: "mono" }, cellText(q, direct)),
          h("td", { class: "mono" }, built?.p50 != null && direct?.p50 != null ? missText(q, built.p50 - direct.p50) : "–")))))));
  };
  // (append prints a false; h() is what skips one)
  body.append(...[
    h("p", { class: "lede" }, `The panel is also asked for ${how.name} directly, in a separate call that asks about no parts. Where the two disagree, a model's view of the whole economy and its views of the parts do not fit together.`),
    h("details", { class: "wording" }, h("summary", {}, "The question asked"),
      h("p", {}, q.stem + "\n" + q.horizons.map(z => "• " + z.text).join("\n")), h("p", {}, q.details)),
    h("div", { class: "dialog-controls" }, choose(ds, "scen", "Scenario", CONDITIONS.map(c => [c.id, c.label.replace(" progress", "")]), draw)),
    out, !d && noModelRun(),
    h("h3", {}, "Each model's reasoning for its direct forecast"), ...rationales(q)].filter(Boolean));
  draw();
}

// The two forecasts at each date: the detailed one filled, the direct one a ring, each with its 80% range.
function compareChart(q, d, rows, sc) {
  const box = h("div", { class: "chart compare" });
  const marks = rows.flatMap(r => [r.built, r.direct]).filter(c => c?.p50 != null);
  if (!marks.length) return box;
  const ys = marks.flatMap(c => [c.p10, c.p50, c.p90]).filter(v => v != null);
  requestAnimationFrame(() => {
    const f = frame(box, q, "compare", -0.5, rows.length - 0.5, ys), { svg, X, Y } = f;
    svg.setAttribute("aria-label", `${q.short}, detailed and direct forecasts, ${sc.label}. The table below has the values.`);
    rows.forEach((r, i) => {
      f.tick(i, periodName(q, r.z.id));
      for (const [c, dx, ring] of [[r.built, -6, false], [r.direct, 6, true]]) {
        if (c?.p50 == null) continue;
        if (c.p10 != null && c.p90 != null) svg.append(s("line", { x1: X(i) + dx, x2: X(i) + dx, y1: Y(c.p10), y2: Y(c.p90), stroke: sc.color, "stroke-width": 2, opacity: .5, "stroke-linecap": "round" }));
        svg.append(s("circle", { cx: X(i) + dx, cy: Y(c.p50), r: 5, fill: ring ? "var(--panel)" : sc.color, stroke: ring ? sc.color : "var(--panel)", "stroke-width": 2 }));
      }
    });
    if (Y(0) > f.m.t && Y(0) < f.H - f.m.b) svg.append(s("line", { x1: f.m.l, x2: f.W - f.m.r, y1: Y(0), y2: Y(0), stroke: "var(--line)" }));
    box.replaceChildren(svg, h("div", { class: "legend" },
      h("span", {}, h("i", { class: "dot-key", style: `background: ${sc.color}` }), `Detailed (built from ${d ? PARTS[d.axis][1] : "its parts"})`),
      h("span", {}, h("i", { class: "dot-key ring", style: `border-color: ${sc.color}` }), "Direct (asked as one number)"),
      h("span", {}, "Lines: 80% ranges")));
  });
  return box;
}

// ── Human forecasts ─────────────────────────────────────────────────────────
// The survey asked the experts its own questions. Where the detailed forecast can be restated as one
// of them (d.human: growth over the survey's five-year windows), the two are set in one table. Else
// they are set side by side, with a note on how the questions differ (d.survey_note).
function humanView(q, d, body) {
  const ids = [q.survey_question, ...(q.related_survey_questions || [])].filter(Boolean);
  const sqs = ids.map(id => (D.survey_questions || []).find(x => x.id === id)).filter(Boolean);
  const cols = CONDITIONS;
  const humanRows = (sid, hz) => HUMAN_PANELS.map(panel => h("tr", {}, h("th", { scope: "row" }, panel.label), cols.map(c => {
    const at = stat => humanCell(sid, hz, c.id, panel.id, stat);
    const median = at("p50");
    if (!median) return h("td", {}, "–");
    const lo = at("p10"), hi = at("p90");
    return h("td", { class: "mono" }, withRange(q, Number(median.value), lo && Number(lo.value), hi && Number(hi.value)) + " (n=" + median.respondents + ")");
  })));
  const group = (title, date) => h("tr", { class: "source-group" }, h("th", { colspan: 5, scope: "rowgroup" }, title, forecastDate(date)));
  const table = (heading, detailedRow, humans) => h("div", { class: "scroll" }, h("table", { class: "tv" },
    h("thead", {}, h("tr", {}, h("th", {}, heading), cols.map(c => h("th", {}, c.label.replace(" progress", ""))))),
    h("tbody", {}, group("Model forecasts", d && formatRunDate(d.date)), detailedRow, ...humans)));
  const wording = sq => h("details", { class: "wording" },
    h("summary", {}, sqs.length > 1 ? `The question the experts answered: ${sq.short}` : "The question the experts answered"),
    h("p", {}, sq.stem + "\n" + sq.horizons.map(z => "• " + z.text).join("\n")), h("p", {}, sq.details));
  const hzs = [...new Set(sqs.flatMap(sq => sq.horizons.map(z => z.id)))];
  if (d?.human) {
    // Restated for the survey's windows: the five years before each date.
    const windows = { "2030": "2025–2029", "2050": "2045–2049" }, sid = sqs[0]?.id;
    body.append(...[
      h("p", { class: "lede" }, "The human experts answered the survey's own question, which asks for average growth over five years. The detailed forecast is restated for the same windows."
        + (d.survey_note ? " " + d.survey_note : "")),
      ...sqs.map(wording),
      ...Object.keys(windows).map(hz => table(`${hz}: growth over ${windows[hz]}`,
        h("tr", {}, h("td", {}, h("b", {}, "Detailed, restated")), cols.map(c => h("td", { class: "mono" }, cellText(q, d.human[hz]?.[c.id])))),
        [group("Human forecasts", humanSurveyDate), ...humanRows(sid, hz)])),
      h("p", { class: "note" }, "The survey's question resolves on the annual growth rates of the five years before its date: 2025 to 2029 for 2030, so growth from 2024 to 2029. "
        + (d.human.growth_2025 != null ? `For 2030 the restatement uses 2025's published growth (${fmt(q, d.human.growth_2025)}) and the forecast growth from 2025 to 2029. `
          : "For 2030 the restatement needs 2025's published growth, which the page's record does not have yet. ")
        + "For 2050 it is approximate: the detailed forecast's nearest window, 2046 to 2050, is one year later than the survey's.")]);
    return;
  }
  // Side by side: the detailed forecast for each of the survey's dates, and the experts' answers.
  body.append(...[
    h("p", { class: "lede" }, [d?.survey_note, "The two are set side by side, but they are not exactly the same measure."].filter(Boolean).join(" ")),
    ...sqs.map(wording),
    ...hzs.map(hz => table(hz,
      h("tr", {}, h("td", {}, h("b", {}, `Detailed, ${horizonLabel(q, hz).toLowerCase()}`)), cols.map(c => h("td", { class: "mono" }, cellText(q, d?.ensemble[hz]?.[c.id])))),
      sqs.flatMap(sq => [group(sqs.length > 1 ? `Human forecasts: ${sq.short}` : "Human forecasts", humanSurveyDate), ...humanRows(sq.id, hz)]))),
    !d && noModelRun()].filter(Boolean));
}

// ── Scenarios ───────────────────────────────────────────────────────────────
function scenarioText(d, body) {
  const t = D.scenario_text || {};
  body.append(...[t.preamble && h("p", {}, t.preamble),
    ...(t.items || []).map(sc => h("section", { class: "scenario" }, h("h3", {}, sc.label),
      h("dl", {}, sc.indicators.map(i => [h("dt", {}, i.name), h("dd", {}, i.text)])))),
    t.footnote && h("p", { class: "note" }, t.footnote)].filter(Boolean));
  const probs = d?.probabilities || {};
  const rows = [["Model panel", probs.ensemble], ...d?.models.map(label => [label, probs[label]]) || []].filter(([, p]) => p);
  if (rows.length) body.append(h("h3", {}, "How likely each model finds them"),
    h("p", { class: "note" }, "From the detailed forecast's run. The unconditional detailed forecast mixes each model's scenarios by these probabilities."),
    h("div", { class: "scroll" }, h("table", { class: "tv" },
      h("thead", {}, h("tr", {}, h("th", {}, "Probability"), SCEN.map(sc => h("th", {}, sc.label)))),
      h("tbody", {}, rows.map(([label, p]) => h("tr", {}, h("td", {}, label), SCEN.map(sc => h("td", { class: "mono" }, p[sc.id] == null ? "–" : Math.round(p[sc.id]) + "%"))))))));
}
