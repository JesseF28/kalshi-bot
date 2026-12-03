import {candleChart, curveChart, hourLabel, hourlyChart, pct} from "/charts.js";
import {defaultConfig, feeFor, localParts, scoreReplay, validConfig} from "/replay.js";

const navigation = [
  ["overview", "Overview", "◈"], ["reports", "Reports", "▤"], ["charts", "Charts", "▥"],
  ["events", "Events", "◷"], ["backtests", "Backtests", "▦"], ["lab", "Strategy Lab", "◇"],
  ["scorecard", "Strategy scorecard", "▥"],
  ["journal", "Paper journal", "✓"], ["paper-book", "Paper Book", "▣"], ["live", "Live monitor", "◉"],
];
const main = document.querySelector("#main");
const dialog = document.querySelector("#detail");
const detail = document.querySelector("#detail-content");
const localStateKey = "bitcoin-research-desk-v1";
const weekday = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/Chicago", month: "short", day: "numeric", year: "numeric",
  hour: "numeric", minute: "2-digit", second: "2-digit",
});
const currency = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
const number = new Intl.NumberFormat("en-US");
const esc = value => String(value ?? "").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));
const bp = value => value == null ? "—" : `${Number(value).toFixed(2)} bp`;
const signed = (value, decimals = 2) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value).toFixed(decimals)}`;
const money = value => value == null ? "—" : currency.format(value);
const cents = value => value == null ? "—" : `${(Number(value) * 100).toFixed(2)}¢`;
const pnl = value => money(Math.abs(value)) === "$0.00" ? "$0.00" : `${value > 0 ? "+" : "−"}${money(Math.abs(value))}`;
const pnlClass = value => value > 0 ? "positive" : value < 0 ? "negative" : "";
const ct = value => value ? `${weekday.format(new Date(value))} CT` : "—";
const opt = (value, label, current) => `<option value="${esc(value)}" ${String(value) === String(current) ? "selected" : ""}>${esc(label)}</option>`;
const checked = value => value ? "checked" : "";
const reportHref = path => `#reports/${encodeURIComponent(path)}`;
const localAsset = path => `/research/${path.split("/").map(encodeURIComponent).join("/")}`;
const safeExternal = url => typeof url === "string" && /^https?:\/\//i.test(url) ? url : null;
const activeDefault = 40.10;

function readJournal() {
  try {
    const value = JSON.parse(localStorage.getItem(localStateKey));
    if (Array.isArray(value?.strategies) && Array.isArray(value?.trades)) return value;
  } catch {
    // A new or unavailable browser store starts with an empty journal.
  }
  return {strategies: [], trades: []};
}

const state = {
  data: null, reports: [], error: "", chartMode: "rates", eventKind: "all", eventSearch: "",
  lab: {...defaultConfig}, backtest: {...defaultConfig}, journal: readJournal(), live: null,
  liveLoading: false, liveError: "", account: null, accountLoading: false,
  replayRows: [], message: "", reportLoad: 0, dialogLoad: 0,
  paperBook: null, paperBookLoading: false, paperBookError: "",
  historicalJournal: null, historicalJournalLoading: false, historicalJournalError: "", historicalFilter: "all",
  scorecard: null, scorecardLoading: false, scorecardError: "", scorecardSplit: "all", scorecardFilter: "all",
};

async function api(path) {
  const response = await fetch(path, {cache: "no-store"});
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.error || `Request failed (${response.status})`);
  }
  return response.json();
}

function route() {
  const [page, ...rest] = location.hash.slice(1).split("/");
  let parameter = "";
  try { parameter = decodeURIComponent(rest.join("/")); } catch { /* An invalid link opens the default view. */ }
  return [navigation.some(([id]) => id === page) ? page : "overview", parameter];
}

function pageHead(title, text, label = "Bitcoin research") {
  return `<section class="page-head"><p class="eyebrow">${label}</p><h1>${title}</h1><p class="lede">${text}</p></section>`;
}

function metric(label, value, foot = "") {
  return `<article class="panel stat"><div class="label">${label}</div><div class="number">${value}</div><small>${foot}</small></article>`;
}

function table(headers, rows, label, long = false) {
  const heading = headers.map(header => `<th scope="col">${header}</th>`).join("");
  const body = rows.length ? rows.map(cells => `<tr>${cells.map(cell => `<td>${cell}</td>`).join("")}</tr>`).join("")
    : `<tr><td class="empty-cell" colspan="${headers.length}">No results match these filters.</td></tr>`;
  return `<div class="table-wrap ${long ? "long" : ""}" tabindex="0" aria-label="${esc(label)}"><table><thead><tr>${heading}</tr></thead><tbody>${body}</tbody></table></div>`;
}

function chartMarkup(id, label, type = "") {
  return `<canvas id="${id}" class="chart ${type}" tabindex="0" aria-label="${esc(label)}">${esc(label)}</canvas><output class="chart-detail" id="${id}-detail" aria-live="polite"></output>`;
}

function hourlyPanel(compact = false) {
  const legend = state.chartMode === "lift" ? "Whiskers are 95% intervals resampled by week."
    : '<span><i class="swatch"></i>Active preceding hour</span><span><i class="swatch inactive"></i>Inactive preceding hour</span>';
  return `<section class="panel"><div class="panel-head"><div><h2>When volatility carries forward</h2><p class="muted">A 0.50% move or larger in the next 15 minutes</p></div>
    ${compact ? '<a class="button button-small" href="#charts">Explore all hours</a>' : '<div class="tabs"><button class="button button-small" data-action="chart-rates">Rates</button><button class="button button-small" data-action="chart-lift">Lift</button></div>'}</div>
    <div class="legend">${legend}</div>${chartMarkup("hourly-chart", "Hourly Bitcoin volatility with active and inactive rates", compact ? "short" : "")}
    <p class="source">Binance BTCUSDT spot · Dec 2, 2025 – Dec 1, 2026 UTC dates · clock hours in Central Time</p></section>`;
}

function startHourly(mode = state.chartMode) {
  hourlyChart(document.querySelector("#hourly-chart"), state.data.hourly, document.querySelector("#hourly-chart-detail"), mode);
}

function showOverview() {
  const source = state.data;
  const peak = source.hourly.reduce((best, row) => row.lift > best.lift ? row : best);
  const rich = source.hourly.reduce((best, row) => row.active_n > best.active_n ? row : best);
  const fed = scoreReplay(source.replays.fomc, {...defaultConfig, dataset: "fomc", rule: "Fed statement fade"});
  const moss = scoreReplay(source.replays.moss, {...defaultConfig, rule: "Moss v1.0.28", lag: "5"});
  const reports = state.reports.filter(report => report.category === "Reports");
  const events = source.macro.events.length + source.geopolitical.events.length;
  main.innerHTML = `<section class="hero"><div><p class="eyebrow">Market research workspace</p><h1>Bitcoin<br>Research Desk</h1><p class="lede">Explore 15-minute price behavior, trace the evidence behind each strategy, and follow new windows in your paper journal.</p><a class="button button-primary" href="#backtests">Explore the backtests</a></div>
    <div class="hero-facts"><div class="fact"><span class="number">${hourLabel(peak.hour_ct)}</span><div><strong>Strongest volatility lift</strong><small>${pct(peak.active_rate)} after active hours · ${peak.active_n} active windows</small></div></div>
    <div class="fact"><span class="number">${hourLabel(rich.hour_ct)}</span><div><strong>Most active observations</strong><small>${rich.active_n} windows · ${pct(rich.active_rate)} big-move rate</small></div></div></div></section>
    <div class="grid grid-4 section">${metric("Hourly comparison", number.format(source.hourly_summary.windows), "Binance 15-minute windows")}${metric("Saved Kalshi markets", number.format(source.replays.moss.trades.length + source.replays.fomc.trades.length), "Two historical replay samples")}${metric("Events to explore", number.format(events), "Economic reports and headlines")}${metric("Fed-day replay", `${fed.wins}/${fed.rows.length}`, `${signed(fed.mean * 100)}¢ net per contract · small sample`)}</div>
    <div class="split section">${hourlyPanel(true)}<section class="panel"><div class="panel-head"><div><h2>Research library</h2><p class="muted">Reports and reproducible inputs</p></div></div><div class="list">
    ${reports.map(report => `<div class="list-row"><div><a href="${reportHref(report.path)}">${esc(report.name)}</a><p><small>${esc(report.title)}</small></p></div><span class="pill">Report</span></div>`).join("")}
    <div class="list-row"><div><a href="#lab/fomc">Fed-day sensitivity</a><p><small>Seven quoted entries and fee assumptions</small></p></div><span class="pill amber">Small sample</span></div>
    <div class="list-row"><div><a href="#backtests/moss/5">Moss five-minute entry</a><p><small>${moss.rows.length} signals · ${signed(moss.mean * 100)}¢ per contract</small></p></div></div></div></section></div>`;
  startHourly("rates");
}

async function showReports(parameter) {
  const request = ++state.reportLoad;
  const selected = state.reports.find(report => report.path === parameter) ?? state.reports[0];
  main.innerHTML = `${pageHead("Research library", "Read the reports, then open their methods, charts, and source data in context.")}
    <div class="report-layout"><aside class="panel report-sidebar"><label class="field"><span>Find a report</span><input id="report-search" type="search" placeholder="Search by title"></label><div class="report-list" id="report-list"></div></aside>
    <article id="report-body" class="panel prose"><p role="status">Loading report…</p></article></div>`;
  function fillList() {
    const search = document.querySelector("#report-search").value.trim().toLowerCase();
    const matches = state.reports.filter(report => `${report.title} ${report.name}`.toLowerCase().includes(search));
    document.querySelector("#report-list").innerHTML = ["Reports", "Research notes"].map(category => {
      const links = matches.filter(report => report.category === category).map(report =>
        `<a href="${reportHref(report.path)}" ${report.path === selected?.path ? 'aria-current="page"' : ""}>${esc(report.name)}</a>`).join("");
      return links ? `<small>${category}</small>${links}` : "";
    }).join("") || '<p class="muted">No matching reports.</p>';
  }
  document.querySelector("#report-search").addEventListener("input", fillList);
  fillList();
  if (!selected) {
    document.querySelector("#report-body").textContent = "No saved reports were found.";
    return;
  }
  try {
    const result = await api(`/api/report?${new URLSearchParams({path: selected.path})}`);
    if (route()[0] === "reports" && request === state.reportLoad) {
      document.querySelector("#report-body").innerHTML = result.html;
    }
  } catch (error) {
    if (route()[0] === "reports" && request === state.reportLoad) document.querySelector("#report-body").textContent = error.message;
  }
}

function showCharts() {
  const rows = state.data.hourly;
  const data = state.data.hourly_summary;
  main.innerHTML = `${pageHead("Hourly volatility", "Compare all 24 Central Time hours using the same pre-entry activity threshold.")}
    ${hourlyPanel()}<section class="panel section"><div class="panel-head"><div><h2>Hourly breakdown</h2><p class="muted">Active means the four completed candles averaged at least ${bp(data.activity_threshold_bp)} of absolute movement.</p></div><a class="button button-small" href="${localAsset("reports/bitcoin_hourly_volatility_last_year.png")}">Open chart image</a></div>
    ${table(["Window starts", "Active windows", "Active", "Inactive", "Lift", "95% lift interval"], rows.map(row => [
      `${hourLabel(row.hour_ct)} CT`, number.format(row.active_n), pct(row.active_rate), pct(row.inactive_rate),
      `${signed(row.lift * 100, 1)} pp`, `${(row.lift_low * 100).toFixed(1)} to ${(row.lift_high * 100).toFixed(1)} pp`,
    ]), "Hourly activity comparisons", true)}</section>`;
  startHourly();
}

const eventNames = {
  CPI: "Consumer price index", Payrolls: "Jobs report", PPI: "Producer price index",
  "FOMC statement": "Fed decision", "FOMC press conference": "Fed press conference",
};
const eventTitle = event => eventNames[event.title] ?? event.title;

function eventRows() {
  return [...state.data.macro.events, ...state.data.geopolitical.events.map(event => ({...event, event_type: "Geopolitical"}))]
    .sort((left, right) => new Date(right.timestamp_utc) - new Date(left.timestamp_utc));
}

function drawEvents() {
  const events = eventRows();
  const query = state.eventSearch.toLowerCase();
  const rows = events.map((event, index) => ({event, index})).filter(({event}) =>
    (state.eventKind === "all" || event.event_type === state.eventKind) &&
    (!query || `${eventTitle(event)} ${event.event_type} ${event.timestamp_utc} ${ct(event.timestamp_utc)}`.toLowerCase().includes(query)));
  document.querySelector("#event-table").innerHTML = table(["Event", "Central Time", "First 15m", "Next 15m", ""], rows.map(({event, index}) => [
    esc(eventTitle(event)), `<span class="date-label">${ct(event.timestamp_utc)}</span>`, bp(event.event_bp), bp(event.next_bp),
    `<button type="button" class="button button-small" data-action="event-detail" data-index="${index}">Inspect</button>`,
  ]), "Historical events", true);
  document.querySelector("#event-count").textContent = `${rows.length} events`;
}

function showEvents() {
  const kinds = [...new Set(eventRows().map(event => event.event_type))].sort();
  main.innerHTML = `${pageHead("Event timeline", "See what Bitcoin did around scheduled releases and documented geopolitical headlines.")}
    <section class="panel"><h2>Scheduled releases</h2><p class="muted">2025–26 comparison with nearby windows at the same weekday and time</p>
    ${table(["Release", "Events", "First move", "Matched first", "Next move", "Matched next"], state.data.macro.summary.map(row => [
      esc(eventNames[row.event_type] ?? row.event_type), row.n, bp(row.release_abs_bp), bp(row.release_control_bp), bp(row.next_abs_bp), bp(row.next_control_bp),
    ]), "Macro event movement")}</section>
    <section class="panel section"><div class="panel-head"><div><h2>Historical events</h2><p id="event-count" class="muted"></p></div></div>
    <div class="event-controls"><label class="field"><span>Search events</span><input id="event-search" type="search" value="${esc(state.eventSearch)}" placeholder="Name or date"></label>
    <label class="field"><span>Release or headline</span><select id="event-kind">${opt("all", "All events", state.eventKind)}${kinds.map(kind => opt(kind, eventNames[kind] ?? kind, state.eventKind)).join("")}</select></label></div>
    <div class="section" id="event-table"></div></section>`;
  document.querySelector("#event-kind").onchange = event => { state.eventKind = event.target.value; drawEvents(); };
  document.querySelector("#event-search").oninput = event => { state.eventSearch = event.target.value; drawEvents(); };
  drawEvents();
}

async function openChartDetail(heading, subheading, facts, time, sources = [], detailsMarkup = "") {
  const request = ++state.dialogLoad;
  detail.innerHTML = `<h2 id="detail-title">${esc(heading)}</h2><p class="muted">${esc(subheading)}</p>
    <div class="dialog-meta">${facts.map(fact => `<span class="pill">${esc(fact)}</span>`).join("")}</div>
    ${detailsMarkup}${time ? `<div id="detail-chart-slot"><p class="muted" role="status">Loading Binance candles…</p></div>` : ""}
    ${sources.filter(safeExternal).map((source, i) => `<a class="button button-small" href="${esc(source)}" target="_blank" rel="noopener noreferrer">Source${sources.length > 1 ? ` ${i + 1}` : ""}</a>`).join(" ")}`;
  if (!dialog.open) dialog.showModal();
  if (!time) return;
  try {
    const data = await api(`/api/candles?${new URLSearchParams({at: time})}`);
    if (!dialog.open || request !== state.dialogLoad) return;
    const slot = document.querySelector("#detail-chart-slot");
    if (!data.length) { slot.innerHTML = '<p class="empty">This timestamp is outside the saved Binance candle coverage.</p>'; return; }
    slot.innerHTML = `${chartMarkup("detail-chart", "Binance Bitcoin candles around the selected time", "short")}<p class="source">Binance BTCUSDT spot · Highlight marks the selected event or market open.</p>`;
    candleChart(document.querySelector("#detail-chart"), data, time, document.querySelector("#detail-chart-detail"));
  } catch (error) {
    if (dialog.open && request === state.dialogLoad) document.querySelector("#detail-chart-slot").textContent = error.message;
  }
}

function eventDetail(index) {
  const event = eventRows()[index];
  if (!event) return;
  const sources = event.source ? [event.source] : (event.sources ?? []).map(source => typeof source === "string" ? source : source.url);
  openChartDetail(eventTitle(event), ct(event.timestamp_utc), [
    `Event window ${bp(event.event_bp)}`, `Next window ${bp(event.next_bp)}`,
    `Matched event move ${bp(event.event_control_bp)}`, `Matched next move ${bp(event.next_control_bp)}`,
  ], event.timestamp_utc, sources);
}

function tradeMetrics(result) {
  const total = result.rows.length;
  return `<div class="grid grid-4 section">${metric("Simulated entries", number.format(total), `${result.inScope} markets after input filters`)}
    ${metric("Win rate", total ? pct(result.wins / total) : "—", `${result.wins} settled wins`)}
    ${metric("Net profit / loss", `<span class="${pnlClass(result.net)}">${pnl(result.net)}</span>`, result.mean == null ? "After modeled fees" : `${signed(result.mean * 100)}¢ per contract after fees`)}
    ${metric("Peak-to-trough decline", money(result.drawdown), "Chronological simulated results")}</div>`;
}

function tradeTable(rows) {
  state.replayRows = rows;
  return table(["Market / open", "Side", "Quote", "Result", "Net", ""], rows.map((trade, index) => [
    `<span class="date-label">${ct(trade.open_utc)}</span><br><small class="mono">${esc(trade.ticker)}</small>`,
    `<span class="pill ${trade.side === "yes" ? "mint" : "amber"}">${esc(trade.side.toUpperCase())}</span>`,
    cents(trade.ask), esc(trade.result.toUpperCase()), `<strong class="${pnlClass(trade.net)}">${pnl(trade.net)}</strong>`,
    `<button class="button button-small" data-action="trade-detail" data-index="${index}">Replay</button>`,
  ]), "Simulated Kalshi entries", true);
}

function attachCurve(result) {
  if (!result.rows.length) return;
  curveChart(document.querySelector("#replay-curve"), result.curve, document.querySelector("#replay-curve-detail"), index =>
    index ? `${ct(result.rows[index - 1].observed)} · ${index} entries · ${pnl(result.curve[index])} cumulative` : "Before the first simulated entry · $0.00");
}

function replayBody(replay, result) {
  const sample = [...new Set(result.rows.map(row => row.day))].length;
  return `${tradeMetrics(result)}<section class="panel section"><div class="panel-head"><div><h2>Cumulative replay result</h2><p class="muted">${esc(replay.signal_source)} · ${esc(replay.quote_source)}</p></div><span class="pill ${sample <= 7 ? "amber" : "mint"}">${sample} active dates</span></div>
    ${result.rows.length ? chartMarkup("replay-curve", "Cumulative simulated profit and loss", "short") : '<p class="empty">No scored entries in the selected replay.</p>'}
    ${result.removed.map(note => `<p class="source">${esc(note)}</p>`).join("")}
    <p class="source">Official Kalshi settlement · Historical quotes approximate the entry price and available fills can differ.</p></section>
    <section class="panel section"><div class="panel-head"><div><h2>Trade-by-trade replay</h2><p class="muted">Signal, quote and settlement for each scored window</p></div></div>${tradeTable(result.rows)}</section>`;
}

function tradeDetail(index) {
  const trade = state.replayRows[index];
  if (!trade) return;
  const timeline = table(["Recorded step", "Time or value"], [
    ["Signal available at market open", ct(trade.open_utc)], ["Archived quote", ct(trade.observed)],
    ["Contract closed", ct(trade.close_utc)], ["Estimated entry fee", cents(trade.cost)],
  ], "Trade replay timeline");
  openChartDetail(trade.ticker, "Historical Kalshi simulation · contextual Binance candles", [
    `${trade.side.toUpperCase()} entry at ${cents(trade.ask)}`, `Settled ${trade.result.toUpperCase()}`,
    `Net ${pnl(trade.net)}`, `Prior activity ${bp(trade.activity_bp)}`,
  ], trade.open_utc, [], `${timeline}<div class="section"></div>`);
}

function replayChoice(config) {
  const replay = state.data.replays[config.dataset];
  return `<label class="field"><span>Dataset</span><select name="dataset">${Object.entries(state.data.replays).map(([id, study]) => opt(id, study.label, config.dataset)).join("")}</select></label>
    <label class="field"><span>Entry delay</span><select name="lag">${Object.keys(replay.rules).map(lag => opt(lag, `+${lag} minute${lag === "1" ? "" : "s"}`, config.lag)).join("")}</select></label>
    <label class="field"><span>Signal</span><select name="rule">${Object.keys(replay.rules[config.lag]).map(rule => opt(rule, rule, config.rule)).join("")}</select></label>`;
}

function spotEvidence() {
  const spot = state.data.spot;
  const keyStats = [
    ["Best training hour · midnight CT", spot.time_of_day_hour.winner_stats],
    ["Best training quarter-hour · 5 PM CT", spot.time_of_day_quarter_hour.winner_stats],
    ["Buy after a down candle", spot.trend_rules.strategies.long_after_down_15m],
  ];
  const rows = keyStats.map(([label, stats]) => [label, ...["train", "validation", "holdout", "holdout_2025", "holdout_2026"].map(key => bp(stats?.[key]?.gross_bp))]);
  return `<section class="panel section"><div class="panel-head"><div><h2>Spot evidence across periods</h2><p class="muted">Average gross result on Binance BTCUSDT 15-minute candles</p></div><a class="button button-small" href="${reportHref("reports/Bitcoin 15 minute backtest.md")}">Read the spot study</a></div>
    ${table(["Rule", "2021–23 train", "2024 validation", "2025–26 holdout", "2025", "2026"], rows, "Spot backtest evidence")}</section>`;
}

function showBacktests(parameter) {
  const [dataset, lag] = (parameter ?? "").split("/");
  if (dataset && Object.hasOwn(state.data.replays, dataset)) {
    if (state.backtest.dataset !== dataset) state.backtest = {...defaultConfig, dataset};
    if (lag) state.backtest.lag = lag;
  }
  const config = state.backtest = validConfig(state.data.replays, state.backtest);
  const replay = state.data.replays[config.dataset];
  const result = scoreReplay(replay, config);
  const comparisons = Object.keys(replay.rules[config.lag]).map(rule => {
    const stats = scoreReplay(replay, {...config, rule});
    return [esc(rule), stats.rows.length, stats.rows.length ? pct(stats.wins / stats.rows.length) : "—",
      `<span class="${pnlClass(stats.net)}">${pnl(stats.net)}</span>`, stats.mean == null ? "—" : `${signed(stats.mean * 100)}¢`];
  });
  main.innerHTML = `${pageHead("Backtest explorer", "Review the inputs, compare signal rules, and inspect the simulated entries behind each result.")}
    <section class="panel"><div class="panel-head"><div><h2>${esc(replay.label)}</h2><p class="muted">${ct(replay.start_utc)} through ${ct(replay.end_utc_exclusive)}</p></div><button class="button button-primary" data-action="lab-from-backtest">Open in Strategy Lab</button></div>
    <form id="backtest-form" class="form-grid">${replayChoice(config)}</form>
    <div class="section">${table(["Rule", "Entries", "Win rate", "Net P&L", "Net per contract"], comparisons, "Replay rule comparison")}</div></section>
    ${replayBody(replay, result)}${spotEvidence()}`;
  document.querySelector("#backtest-form").onchange = event => {
    if (!event.target.name) return;
    state.backtest = {...config, [event.target.name]: event.target.value};
    if (event.target.name === "dataset") history.replaceState(null, "", `#backtests/${event.target.value}`);
    showBacktests("");
  };
  attachCurve(result);
}

function labNumber(label, name, value, min, max, step = 1, hint = "") {
  return `<label class="field"><span>${label}</span><input name="${name}" type="number" min="${min}" max="${max}" step="${step}" value="${esc(value)}" ${hint ? `placeholder="${esc(hint)}"` : ""}></label>`;
}

function formLabConfig(form) {
  const input = Object.fromEntries(new FormData(form));
  return {...input, size: Math.max(1, Number(input.size) || 1), slippage: Number(input.slippage) || 0,
    extraFee: Number(input.extraFee) || 0, removeBestDay: input.removeBestDay === "on",
    removeBestTrade: input.removeBestTrade === "on"};
}

function showLab(parameter) {
  if (parameter && Object.hasOwn(state.data.replays, parameter) && state.lab.dataset !== parameter) {
    state.lab = {...defaultConfig, dataset: parameter};
  }
  const config = state.lab = validConfig(state.data.replays, state.lab);
  const replay = state.data.replays[config.dataset];
  const result = scoreReplay(replay, config);
  main.innerHTML = `${pageHead("Strategy Lab", "Change entry filters and execution assumptions, then rerun the saved Kalshi quotes and official settlements.")}
    <section class="panel"><div class="panel-head"><div><h2>Replay assumptions</h2><p class="muted">${esc(replay.quote_source)}</p></div><button class="button" data-action="save-strategy">Save paper strategy</button></div>
    <form id="lab-form"><div class="form-grid">${replayChoice(config)}
    <label class="field"><span>Opening hour in CT</span><select name="hour">${opt("all", "All hours", config.hour)}${Array.from({length: 24}, (_, hour) => opt(hour, hourLabel(hour), config.hour)).join("")}</select></label>
    ${labNumber("Minimum activity in bp", "minimum", config.minimum, 0, 5000, .01, "Any activity")}
    ${labNumber("Maximum ask in cents", "maxAsk", config.maxAsk, 0, 100, .01, "Any quote")}
    <label class="field"><span>Historical start date in CT</span><input type="date" name="from" value="${esc(config.from)}"></label>
    <label class="field"><span>Historical end date in CT</span><input type="date" name="to" value="${esc(config.to)}"></label>
    ${labNumber("Extra fee in cents / contract", "extraFee", config.extraFee, 0, 100, .01)}
    ${labNumber("Slippage in cents / contract", "slippage", config.slippage, 0, 99, .01)}
    ${labNumber("Contracts / entry", "size", config.size, 1, 100, 1)}</div>
    <div class="checks"><label><input type="checkbox" name="removeBestDay" ${checked(config.removeBestDay)}> Remove biggest winning day (CT)</label><label><input type="checkbox" name="removeBestTrade" ${checked(config.removeBestTrade)}> Remove biggest winning trade</label></div>
    <div class="actions section"><button class="button button-primary" type="submit">Run replay</button><button class="button" type="button" data-action="active-filter">Use 40.10 bp activity filter</button><button class="button" type="button" data-action="reset-lab">Reset</button></div></form>
    <p class="source">The activity threshold uses the signal venue’s four completed candles. Added slippage changes the simulated fill. Model fees follow the study’s rounding convention and extra fees are applied per contract.</p></section>
    ${replayBody(replay, result)}`;
  const form = document.querySelector("#lab-form");
  function applyFilters() {
    if (!form.reportValidity()) return;
    const proposal = formLabConfig(form);
    if (proposal.from && proposal.to && proposal.from > proposal.to) {
      form.elements.to.setCustomValidity("Choose an end date on or after the start date.");
      form.elements.to.reportValidity();
      form.elements.to.setCustomValidity("");
      return;
    }
    state.lab = proposal;
    history.replaceState(null, "", `#lab/${state.lab.dataset}`);
    showLab("");
  }
  form.onsubmit = event => { event.preventDefault(); applyFilters(); };
  form.onchange = event => { if (["dataset", "lag", "rule"].includes(event.target.name)) applyFilters(); };
  attachCurve(result);
}

function storeJournal(next) {
  localStorage.setItem(localStateKey, JSON.stringify(next));
  state.journal = next;
}

function openSaveStrategy() {
  const form = document.querySelector("#lab-form");
  if (!form.reportValidity()) return;
  const config = validConfig(state.data.replays, formLabConfig(form));
  detail.innerHTML = `<h2 id="detail-title">Save a paper strategy</h2><p class="muted">New paper entries keep a fixed copy of these replay settings.</p>
    <form id="save-strategy-form" class="small-stack"><label class="field"><span>Strategy name</span><input name="name" value="${esc(config.rule)}" required maxlength="80"></label>
    <label class="field"><span>Trading condition or research note</span><textarea name="note" rows="3" maxlength="400" placeholder="When would you capture this entry?"></textarea></label>
    <button class="button button-primary" type="submit">Save strategy</button></form>`;
  dialog.showModal();
  document.querySelector("#save-strategy-form").onsubmit = event => {
    event.preventDefault();
    const input = Object.fromEntries(new FormData(event.target));
    if (!input.name.trim()) return;
    try {
      const entry = {id: crypto.randomUUID(), name: input.name.trim(), note: input.note.trim(), config, saved: new Date().toISOString()};
      storeJournal({...state.journal, strategies: [...state.journal.strategies, entry]});
      dialog.close();
      state.message = `Saved ${entry.name}.`;
      location.hash = "journal";
    } catch {
      event.target.insertAdjacentHTML("beforeend", '<p class="alert">Browser storage is unavailable for this journal.</p>');
    }
  };
}

function liveQuoteMarkup(live) {
  const spread = live.yes_bid_dollars != null && live.yes_ask_dollars != null
    ? Number(live.yes_ask_dollars) - Number(live.yes_bid_dollars) : null;
  return `<section class="panel"><div class="panel-head"><div><h2>Bitcoin Up or Down</h2><p class="mono muted">${esc(live.market_ticker)}</p></div><div><span class="timer" data-countdown>—</span><br><small>Time to close</small></div></div>
    <div class="grid grid-3"><div class="quote"><strong>${cents(live.yes_ask_dollars)}</strong><p>Yes ask · bid ${cents(live.yes_bid_dollars)}</p></div>
    <div class="quote"><strong>${cents(live.no_ask_dollars)}</strong><p>No ask · bid ${cents(live.no_bid_dollars)}</p></div>
    <div class="quote"><strong>${cents(spread)}</strong><p>Yes spread</p></div></div>
    <p class="source">Window opened ${ct(live.window_open_utc)} · Quote received ${ct(live.observed_at_utc)}</p></section>`;
}

function showLive() {
  const live = state.live;
  const threshold = state.data?.hourly_summary.activity_threshold_bp ?? activeDefault;
  const active = live?.kraken_prior_hour_abs_bp >= threshold;
  main.innerHTML = `${pageHead("Live monitor", "Follow the current Kalshi Bitcoin contract alongside Moss and the activity signal.", "Public market feeds")}
    <div class="actions"><button type="button" class="button button-primary" data-action="refresh-live" ${state.liveLoading ? "disabled" : ""}>${state.liveLoading ? "Refreshing…" : "Refresh quote"}</button>
    <a class="button" href="#journal">Open paper journal</a><span class="pill ${state.liveError ? "amber" : "mint"}">${state.liveError ? "Feed needs refresh" : live ? "Quote received" : "Waiting for data"}</span></div>
    ${state.liveError ? `<p role="alert" class="alert section">${esc(state.liveError)}${live ? " · Showing the last available quote." : ""}</p>` : ""}
    ${live ? `<div class="split section">${liveQuoteMarkup(live)}<section class="panel"><h2>Moss signal</h2><div class="dialog-meta"><span class="pill mint">${esc(live.moss_bias)}</span><span class="pill">${esc(live.moss_regime)}</span></div>
    <p class="flag"><span class="status-dot"></span><strong>${active ? "Active hour" : "Below activity threshold"}</strong></p><p>${bp(live.kraken_prior_hour_abs_bp)} of average absolute movement across four completed Kraken candles.</p>
    <p class="source">Historical threshold ${bp(threshold)} came from Binance spot.</p></section></div>
    <div class="grid grid-2 section">${metric("Kalshi target", money(live.kalshi_target_usd), "Published contract target")}${metric("Kraken candle close", money(live.kraken_btc_usd_candle_close), `Candle ended ${ct(live.window_open_utc)}`)}</div>`
      : '<p class="empty section">The market feed will appear here after a successful refresh.</p>'}
    <section class="panel section"><div class="panel-head"><div><h2>Kalshi account access</h2><p class="muted">${state.account ? esc(state.account.status) : "Check the production order API with your locally configured key."}</p></div>
    <button class="button" data-action="check-account" ${state.accountLoading ? "disabled" : ""}>${state.accountLoading ? "Checking…" : "Verify read access"}</button></div>
    ${state.account?.checked_utc ? `<p class="source">Checked ${ct(state.account.checked_utc)}. Credentials stay on this computer.</p>` : ""}</section>
    <p class="footer-note">Quotes refresh every 30 seconds while this view is visible. Paper entries use the quote time shown above.</p>`;
  updateCountdown();
}

function updateCountdown() {
  const timer = document.querySelector("[data-countdown]");
  if (!timer || !state.live) return;
  const remaining = Math.max(0, Math.ceil((new Date(state.live.window_close_utc) - Date.now()) / 1000));
  timer.textContent = remaining ? `${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, "0")}` : "Closed";
}

async function refreshLive() {
  if (state.liveLoading) return;
  state.liveLoading = true;
  state.liveError = "";
  const page = route()[0];
  if (page === "live") showLive();
  else if (page === "journal") showJournal();
  try {
    state.live = await api("/api/live");
  } catch (error) {
    state.liveError = error.message;
  } finally {
    state.liveLoading = false;
    if (route()[0] === "live") showLive();
    else if (route()[0] === "journal") showJournal();
  }
}

async function checkAccount() {
  if (state.accountLoading) return;
  state.accountLoading = true;
  showLive();
  try {
    state.account = await api("/api/account-status");
  } catch (error) {
    state.account = {status: `Read access could not be verified. ${error.message}`};
  } finally {
    state.accountLoading = false;
    if (route()[0] === "live") showLive();
  }
}

function paperSide(rule, live, chosen) {
  if (rule === "Fed statement fade") return ["yes", "no"].includes(chosen) ? chosen : null;
  if (rule === "Always Yes") return "yes";
  if (rule === "Always No") return "no";
  if (rule === "Moss v1.0.28") return {UP: "yes", DOWN: "no"}[live.moss_bias] ?? null;
  const sign = Math.sign(live.kraken_prior_bar_bp);
  const direction = rule === "Previous candle reversal" ? -sign : sign;
  return direction > 0 ? "yes" : direction < 0 ? "no" : null;
}

function recordPaper(form) {
  const formData = Object.fromEntries(new FormData(form));
  const strategy = state.journal.strategies.find(item => item.id === formData.strategy);
  const live = state.live;
  if (!strategy || !live) throw new Error("Save a strategy and refresh the current quote first.");
  const config = strategy.config;
  const replay = state.data.replays[config.dataset];
  const opened = new Date(live.window_open_utc).getTime();
  const received = new Date(live.observed_at_utc).getTime();
  const age = (Date.now() - received) / 1000;
  const minute = (received - opened) / 60_000;
  if (age > 45 || Date.now() >= new Date(live.window_close_utc).getTime()) throw new Error("Refresh the quote while this contract is still open.");
  if (minute < Number(config.lag) || minute >= Number(config.lag) + 1) {
    throw new Error(`This saved strategy uses the quote from minute ${config.lag}. Refresh during that minute of an eligible window.`);
  }
  const local = localParts(live.window_open_utc);
  if (config.hour !== "all" && local.hour !== Number(config.hour)) throw new Error("The market opened outside the saved strategy’s clock-hour filter.");
  if (config.minimum !== "" && live.kraken_prior_hour_abs_bp < Number(config.minimum)) throw new Error("The latest completed hour falls below the saved activity threshold.");
  if (config.rule === "Fed statement fade" && (local.hour !== 13 || local.minute !== 15 || !formData.fed)) {
    throw new Error("For the Fed rule, use the 1:15 PM Central window on a scheduled statement day and confirm the setup.");
  }
  const side = paperSide(config.rule, live, formData.side);
  const raw = side && live[`${side}_ask_dollars`];
  if (raw == null || raw === false) throw new Error("This rule has no qualified side or quote in the current window.");
  const ask = Number(raw);
  if (config.maxAsk !== "" && ask * 100 > Number(config.maxAsk)) throw new Error("The quote is above the saved maximum ask.");
  const fill = ask + config.slippage / 100;
  if (fill >= 1) throw new Error("The simulated price with slippage meets or exceeds $1.00.");
  if (state.journal.trades.some(trade => trade.strategyId === strategy.id && trade.ticker === live.market_ticker)) {
    throw new Error("This strategy already has a paper entry for the current contract.");
  }
  const fee = feeFor(fill, config.size, replay.fee_rate, replay.fee_rounding_dollars) + config.extraFee * config.size / 100;
  const trade = {id: crypto.randomUUID(), strategyId: strategy.id, ticker: live.market_ticker, side, ask, fill,
    observed: live.observed_at_utc, closes: live.window_close_utc, size: config.size, fee, outcome: null, net: null};
  storeJournal({...state.journal, trades: [...state.journal.trades, trade]});
  state.message = `Recorded a ${side.toUpperCase()} paper entry for ${trade.ticker}.`;
  showJournal();
}

function journalComparisons() {
  return state.journal.strategies.map(strategy => {
    const replay = state.data.replays[strategy.config.dataset];
    const historical = scoreReplay(replay, strategy.config);
    const resolved = state.journal.trades.filter(trade => trade.strategyId === strategy.id && trade.outcome);
    const gross = resolved.reduce((sum, trade) => sum + trade.net, 0);
    const contracts = resolved.reduce((sum, trade) => sum + trade.size, 0);
    return [
      `<strong>${esc(strategy.name)}</strong>${strategy.note ? `<br><small>${esc(strategy.note)}</small>` : ""}`,
      `${esc(strategy.config.rule)} · +${esc(strategy.config.lag)}m`,
      `${historical.rows.length} · ${historical.mean == null ? "—" : `${signed(historical.mean * 100)}¢ / contract`}`,
      `${resolved.length} · ${contracts ? `${signed(gross / contracts * 100)}¢ / contract` : "Awaiting settlement"}`,
    ];
  });
}

function historicalJournalPanel() {
  const journal = state.historicalJournal;
  const heading = `<section class="panel section"><div class="panel-head"><div><h2>Profitable historical replays</h2>
    <p class="muted">Saved when at least one replay period earned money after modeled fees. Here are all periods for each rule.</p></div>
    ${journal?.entries.length ? '<button class="button button-small" data-action="export-historical-journal">Export historical journal</button>' : ""}</div>`;
  if (state.historicalJournalError) {
    return `${heading}<p class="alert" role="alert">${esc(state.historicalJournalError)}</p><button class="button" data-action="retry-historical-journal">Retry</button></section>`;
  }
  if (!journal) return `${heading}<p class="empty" role="status">Loading the historical journal…</p></section>`;
  if (!journal.entries.length) return `${heading}<p class="empty">No historical replay records have been imported.</p></section>`;

  const filters = [["all", "Profitable in any replay"], ["latest", "Latest replay after fees"],
    ["stressed", "Latest replay with worse fills"]];
  const visible = journal.entries.filter(entry => state.historicalFilter === "all" ||
    (entry.periods.at(-1)[state.historicalFilter === "latest" ? "net" : "stressed"] ?? 0) > 0);
  const net = value => value == null ? "—" : `<span class="${pnlClass(value)}">${signed(value * 100)}¢</span>`;
  const rows = visible.map(entry => {
    const latest = entry.periods.at(-1);
    const strongest = entry.periods.reduce((best, item) => (item.net ?? -Infinity) > (best.net ?? -Infinity) ? item : best);
    const source = entry.run ? `#scorecard/${encodeURIComponent(entry.run)}/${entry.width_bp}` : localAsset(entry.source);
    const audit = entry.audit && entry.audit !== entry.source ? ` · <a href="${localAsset(entry.audit)}">Trade audit</a>` : "";
    const history = entry.periods.map(item => `<li>${esc(item.period)} · ${item.n} ${entry.unit}s · ${net(item.net)} after fees · ${net(item.stressed)} worse fills${item.without_best == null ? "" : ` · ${net(item.without_best)} without best day`}</li>`);
    return [`<strong>${esc(entry.name)}</strong><br><small>Per ${entry.unit} · ${entry.stress_cents_per_leg}¢ stress per ${entry.unit === "pair" ? "leg" : "fill"}</small>`,
      `${esc(strongest.period)} · ${strongest.n} ${entry.unit}s<br>${net(strongest.net)} after fees`,
      `${esc(latest.period)} · ${latest.n} ${entry.unit}s<br>${net(latest.net)} after fees · ${net(latest.stressed)} worse fills`,
      `<details><summary>Replay periods</summary><ul>${history.join("")}</ul></details><a href="${source}">Source replay</a>${audit}`];
  });
  return `${heading}<label class="field"><span>Show replays</span><select id="historical-filter">
    ${filters.map(([value, text]) => opt(value, text, state.historicalFilter)).join("")}</select></label>
    <p class="source">${visible.length} of ${journal.entries.length} replay records · saved ${ct(journal.saved_utc)}</p>
    ${table(["Strategy", "Best after fees", "Latest reported sample", "Evidence"], rows, "Historical replay journal", true)}</section>`;
}

function bindHistoricalFilter(renderView) {
  const filter = document.querySelector("#historical-filter");
  if (filter) filter.onchange = event => {
    state.historicalFilter = event.target.value;
    renderView();
    document.querySelector("#historical-filter").focus();
  };
}

async function loadHistoricalJournal() {
  if (state.historicalJournalLoading) return;
  state.historicalJournalLoading = true;
  state.historicalJournalError = "";
  try {
    state.historicalJournal = await api("/api/historical-journal");
  } catch (error) {
    state.historicalJournalError = error.message;
  } finally {
    state.historicalJournalLoading = false;
    if (route()[0] === "journal") showJournal();
    if (route()[0] === "paper-book") showPaperBook();
  }
}

function forwardRules(portfolio) {
  const rules = portfolio.strategies ?? [];
  if (!rules.length) return '<p class="muted">Waiting for a configured worker.</p>';
  return table(["Strategy", "Next entry check (CT)", "Latest decision", "Paper trades", "Realized"], rules.map(rule => [
    `<strong>${esc(rule.name)}</strong><br><small>Contract minute ${rule.entry_minute} · ${rule.max_contracts} max · ${rule.wide_quote_contracts ? `${rule.wide_quote_contracts} with spread over ${esc(rule.size_down_spread_cents)}¢ or missing bid` : `${esc(rule.slippage_cents)}¢ fill stress`}</small>`,
    ct(rule.next_entry_utc),
    rule.last_decision ? `${esc(rule.last_decision.explanation)}<br><small>${ct(rule.last_decision.observed)}</small>` : "Awaiting first decision",
    rule.trade_count, pnl(rule.realized),
  ]), "Running paper strategy rules");
}

function forwardJournalPanel() {
  const portfolio = state.paperBook;
  if (!portfolio) return state.paperBookError ? `<p class="alert" role="alert">${esc(state.paperBookError)}</p>` : "";
  return `<section class="panel section"><div class="panel-head"><div><h2>Forward paper journal</h2><p class="muted">${esc(portfolio.message)}</p></div>
    <span class="pill ${portfolio.state === "Running" ? "mint" : "amber"}">${esc(portfolio.state)}</span></div>
    ${forwardRules(portfolio)}<h3>Recent entries and skips</h3>
    ${table(["Observed (CT)", "Market", "Strategy", "Decision"], portfolio.decisions.map(entry => [ct(entry.observed), esc(entry.ticker),
      esc(entry.strategy), esc(entry.explanation)]), "Forward paper decisions", true)}
    <h3>Forward positions</h3>
    ${table(["Market", "Strategy", "Side & size", "Fill", "Status", "Net"], portfolio.trades.map(trade => [esc(trade.ticker),
      esc(trade.strategy), `${esc(trade.side.toUpperCase())} × ${trade.contracts}`, cents(trade.fill),
      trade.outcome ? `Settled ${esc(trade.outcome.toUpperCase())}` : "Open", trade.net == null ? "—" : pnl(trade.net),
    ]), "Forward paper positions", true)}</section>`;
}

function showJournal() {
  const {strategies, trades} = state.journal;
  const settled = trades.filter(trade => trade.outcome);
  const total = settled.reduce((sum, trade) => sum + trade.net, 0);
  main.innerHTML = `${pageHead("Paper journal", "Capture simulated entries with frozen rules and compare official settlements with the saved replay.", "Forward testing")}
    ${state.message ? `<p class="alert" role="status">${esc(state.message)}</p>` : ""}
    <div class="grid grid-3">${metric("Saved strategies", strategies.length, "Fixed rule snapshots")}${metric("Settled paper entries", settled.length, `${trades.length - settled.length} awaiting settlement`)}${metric("Paper net", pnl(total), "After simulated entry costs")}</div>
    <div id="journal-forward">${forwardJournalPanel()}</div>${historicalJournalPanel()}
    <section class="panel section"><div class="panel-head"><div><h2>Saved strategies</h2><p class="muted">Historical and forward results use the same saved rule settings.</p></div><div class="actions"><a class="button" href="#lab">Open Strategy Lab</a><a class="button" href="#paper-book">Open Paper Book</a></div></div>
    ${strategies.length ? table(["Strategy", "Rule", "Historical replay", "Paper results"], journalComparisons(), "Strategy evidence comparison") : '<p class="empty">Set up a replay in Strategy Lab and choose Save paper strategy.</p>'}</section>
    ${strategies.length ? `<section class="panel section"><div class="panel-head"><div><h2>Capture a live quote</h2><p class="muted">${state.live ? `${esc(state.live.market_ticker)} · ${ct(state.live.observed_at_utc)}` : "Refresh to get the current contract and quote."}</p></div>
      <button class="button" data-action="refresh-live" ${state.liveLoading ? "disabled" : ""}>${state.liveLoading ? "Refreshing…" : "Refresh quote"}</button></div>
      ${state.liveError ? `<p class="alert">${esc(state.liveError)}</p>` : ""}
      <form id="paper-form"><div class="form-grid"><label class="field"><span>Frozen strategy</span><select name="strategy">${strategies.map(strategy => opt(strategy.id, strategy.name, "")).join("")}</select></label>
      <label class="field"><span>Side for Fed rule</span><select name="side">${opt("", "Select side if testing Fed", "")}${opt("yes", "Yes", "")}${opt("no", "No", "")}</select></label></div>
      <div class="checks"><label><input type="checkbox" name="fed"> Confirm the scheduled Fed setup and Binance direction</label></div>
      <button class="button button-primary section" type="submit" ${!state.live ? "disabled" : ""}>Record simulated entry</button></form>
      <p class="source">Moss, benchmarks and Kraken candle rules use the live signal. The Fed rule uses the side you confirm. Capture records the actual observed quote time. All entries are paper only.</p></section>` : ""}
    <section class="panel section"><div class="panel-head"><div><h2>Paper entries</h2><p class="muted">Saved in this browser’s local storage.</p></div><div class="actions"><button class="button" data-action="settle-paper" ${!trades.some(trade => !trade.outcome) ? "disabled" : ""}>Check settlements</button><button class="button" data-action="export-journal">Export journal</button></div></div>
    ${table(["Market", "Side", "Quote", "Status", "Net"], trades.slice().reverse().map(trade => [
      `<span class="mono">${esc(trade.ticker)}</span><br><small>${ct(trade.observed)}</small>`, esc(trade.side.toUpperCase()), cents(trade.ask),
      esc(trade.outcome ? `Settled ${trade.outcome.toUpperCase()}` : "Pending"), trade.net == null ? "—" : pnl(trade.net),
    ]), "Paper trade history", true)}</section>`;
  bindHistoricalFilter(showJournal);
  const form = document.querySelector("#paper-form");
  if (form) form.onsubmit = event => {
    event.preventDefault();
    try { recordPaper(form); }
    catch (error) { state.message = error.message; showJournal(); }
  };
}

const scorecardPeriods = {validation: "Earlier replay", evaluation: "Later replay", confirmation: "Separate confirmation"};
const decisionLabels = {simulated_entry: "Simulated entry", insufficient_price_edge: "Quote too expensive",
  no_event: "Event unavailable", no_opening_ladder: "Strike ladder unavailable", no_strike_pair: "No matching strikes",
  no_two_sided_quote: "Missing two-sided quote", cost_ge_maximum_payout: "Cost meets or exceeds payout",
  missing_buy_quote: "Required buy quote missing", crossed_quote: "Crossed quote",
  forecast_unavailable: "Forecast unavailable", invalid_settlement: "Settlement unavailable",
  inconsistent_settlement: "Inconsistent settlement", fee_override: "Different fee schedule"};
const scoreStatus = key => esc(decisionLabels[key] ?? key.replaceAll("_", " "));
const scorePct = value => value == null ? "—" : pct(value, 2);
const scoreNet = value => value == null ? "—" : `<span class="${pnlClass(value)}">${signed(value * 100)}¢</span>`;
const nominalWidth = width => `±${(width / 100).toFixed(2)}%`;

function scorecardReview(index) {
  const row = state.scorecard?.decisions[index];
  if (!row) return;
  const fields = [["Window", ct(row.start_utc)], ["Quote", ct(row.quote_utc)], ["Settlement time", ct(row.close_utc)],
    ["Bitcoin reference", money(row.anchor)], ["Prior-hour activity", bp(row.activity_bp)],
    ["Forecast", scorePct(row.forecast)], ["Break-even", scorePct(row.break_even)],
    ["Break-even with worse fills", scorePct(row.stressed_break_even)], ["Pair fees", cents(row.fee)],
    ["Debit after fees", money(row.debit)], ["Debit with worse fills", money(row.stressed_debit)],
    ["Official payout", money(row.payout)], ["Net at quote", scoreNet(row.net)], ["Net with worse fills", scoreNet(row.stressed_net)]];
  const legs = row.lower_ticker ? table(["Market", "Strike", "Side", "Quote bid / ask", "Modeled fill", "Result"],
    ["lower", "upper"].map(leg => [esc(row[`${leg}_ticker`]), money(row[`${leg}_strike`]), esc(row[`${leg}_side`]) || "—",
      `${cents(row[`${leg}_bid`])} / ${cents(row[`${leg}_ask`])}`, cents(row[`${leg}_fill`]), esc(row[`${leg}_result`])]), "Pair legs") : "";
  detail.innerHTML = `<h2 id="detail-title">${esc(row.event ?? "Replay window")}</h2><p>${scoreStatus(row.status)} · ${scorecardPeriods[row.split]}</p>
    <dl class="score-facts">${fields.map(([label, value]) => `<div><dt>${label}</dt><dd>${value}</dd></div>`).join("")}</dl>${legs}`;
  dialog.showModal();
}

function showScorecard() {
  const data = state.scorecard;
  const head = pageHead("Strategy scorecard", "Compare quoted and worse-fill returns, then inspect the decisions behind each historical replay.");
  if (!data) {
    main.innerHTML = `${head}${state.scorecardError ? `<p class="alert" role="alert">${esc(state.scorecardError)}</p><button class="button" data-action="refresh-scorecard">Retry</button>`
      : '<p class="empty" role="status">Loading the strategy replays…</p>'}`;
    return;
  }
  const current = data.summary.find(row => row.run === data.run && row.width_bp === data.width_bp);
  const periods = Object.entries(scorecardPeriods).filter(([key]) => current[key]);
  const samples = periods.map(([key, label]) => {
    const result = current[key];
    const interval = result.stressed_ci?.map(value => `${signed(value * 100)}¢`).join(" to ");
    return [label, `${result.n}/${result.windows} · ${result.days} days`,
      result.actual_width_bp == null ? "—" : nominalWidth(result.actual_width_bp), scorePct(result.hit_rate), scorePct(result.break_even),
      scoreNet(result.net), scoreNet(result.stressed_net), scoreNet(result.without_best_day), esc(interval ?? "—"),
      result.brier == null ? "—" : `${result.brier.toFixed(4)} / ${result.quote_brier.toFixed(4)}`];
  });
  const filtered = data.decisions.map((row, index) => ({row, index})).filter(({row}) =>
    (state.scorecardSplit === "all" || row.split === state.scorecardSplit) &&
    (state.scorecardFilter === "all" || (state.scorecardFilter === "entries") === (row.status === "simulated_entry")));
  const chartRows = data.decisions.filter(row => row.status === "simulated_entry" &&
    (state.scorecardSplit === "all" || row.split === state.scorecardSplit));
  const auditRows = filtered.map(({row, index}) => [
    `<button class="text-button" type="button" data-action="scorecard-decision" data-index="${index}">${ct(row.start_utc)}</button><br><small>${scorecardPeriods[row.split]}</small>`,
    scoreStatus(row.status), row.lower_strike == null ? "—" : `${money(row.lower_strike)} / ${money(row.upper_strike)}`,
    scorePct(row.forecast), scorePct(row.break_even), money(row.payout),
    row.status === "simulated_entry" ? scoreNet(row.net) : "—", row.status === "simulated_entry" ? scoreNet(row.stressed_net) : "—",
  ]);
  const searchRows = data.summary.filter(row => row.run === data.run).map(row => [
    `<button class="text-button" data-action="scorecard-width" data-width="${row.width_bp}" ${row.width_bp === data.width_bp ? 'aria-current="true"' : ""}>${nominalWidth(row.width_bp)}</button>`,
    row.validation.n, scoreNet(row.validation.net), scoreNet(row.validation.stressed_net),
    row.evaluation.n, scoreNet(row.evaluation.net), scoreNet(row.evaluation.stressed_net), esc(row.evidence),
  ]);
  const prior = Object.entries(data.prior_15m.strategies).map(([name, value]) => [esc(name), value.parameters?.lag ?? "—",
    value.validation?.n ?? "—", scoreNet(value.validation?.net), scoreNet(value.validation?.stressed_net),
    value.holdout?.n ?? "—", scoreNet(value.holdout?.net), scoreNet(value.holdout?.stressed_net),
    esc(value.activation ? "Passed" : value.reason ?? "Pending evidence")]);
  const quoteRule = data.run === "wide-buy-quotes"
    ? "Both buy prices are required. The opposite-side quotes may be absent."
    : "Both markets must show valid two-sided quotes.";
  main.innerHTML = `${head}<section class="panel"><div class="panel-head"><div><h2>Hourly Bitcoin spreads</h2>
    <p class="muted">One contract per leg · quotes one minute into the hour · official Kalshi settlements</p></div>
    <span class="pill ${current.evidence === "Historical evidence passes" ? "mint" : "amber"}">${esc(current.evidence)}</span></div>
    <div class="form-grid"><label class="field"><span>Replay</span><select id="scorecard-run" ${state.scorecardLoading ? "disabled" : ""}>
    ${Object.entries(data.runs).map(([id, run]) => opt(id, run.label, data.run)).join("")}</select></label>
    <label class="field"><span>Nominal width</span><select id="scorecard-width" ${state.scorecardLoading ? "disabled" : ""}>
    ${data.runs[data.run].widths.map(width => opt(width, nominalWidth(width), data.width_bp)).join("")}</select></label></div>
    ${state.scorecardLoading ? '<p role="status" class="muted">Running replay…</p>' : ""}
    ${state.scorecardError ? `<p class="alert" role="alert">${esc(state.scorecardError)}</p>` : ""}
    <p class="source">${quoteRule} Price-filtered runs require the forecast to beat the worse-fill break-even by ${data.minimum_edge * 100} percentage points. Worse fills add 1¢ per leg.</p></section>
    <section class="panel section"><h2>Results by period</h2>
    ${table(["Period", "Pairs / windows", "Avg. actual width", "Hit rate", "Break-even", "Net / pair", "Worse fills", "Without best day", "90% interval · worse fills", "Brier · model / quote cost"], samples, "Scorecard by time period")}
    <p class="source">The interval resamples Central Time days. A lower Brier score is better. Forecast accuracy includes every priced forecast. This compares the model probability with the probability required by the quoted cost and fees.</p></section>
    <section class="panel section"><h2>Width comparison</h2>
    ${table(["Width", "Earlier pairs", "Earlier net", "Earlier worse fills", "Later pairs", "Later net", "Later worse fills", "Evidence"], searchRows, "Comparison across widths", true)}</section>
    <section class="panel section"><div class="panel-head"><div><h2>Decision audit</h2><p class="muted">Open any window for both legs, prices, outcome, and fees.</p></div><button class="button" data-action="scorecard-export">Export replay JSON</button></div>
    <div class="form-grid"><label class="field"><span>Period</span><select id="scorecard-period">${opt("all", "All periods", state.scorecardSplit)}
    ${periods.map(([key, label]) => opt(key, label, state.scorecardSplit)).join("")}</select></label>
    <label class="field"><span>Decisions</span><select id="scorecard-decision-filter">${[["all", "All decisions"], ["entries", "Entries"], ["skips", "Skipped"]].map(([key, label]) => opt(key, label, state.scorecardFilter)).join("")}</select></label></div>
    <p class="source">${filtered.length} matching windows · cumulative P&amp;L on simulated entries with worse fills</p>
    ${chartRows.length ? chartMarkup("scorecard-curve", "Cumulative replay P&L with worse fills", "short") : ""}
    ${table(["Opening time (CT)", "Decision", "Lower / upper", "Forecast", "Break-even", "Payout", "Net", "Worse fills"], auditRows, "Hourly replay decisions", true)}</section>
    <section class="panel section"><div class="panel-head"><div><h2>15-minute strategy search</h2><p class="muted">Saved results per contract</p></div><a class="button button-small" href="#backtests">Open Backtests</a></div>
    ${table(["Strategy", "Entry minute", "Earlier trades", "Earlier net", "Earlier worse fill", "Later trades", "Later net", "Later worse fill", "Evidence"], prior, "Saved 15-minute strategy review")}
    <p class="source">${esc(data.prior_15m.activation_rule)}</p></section>`;
  document.querySelector("#scorecard-run").onchange = event => {
    const widths = data.runs[event.target.value].widths;
    loadScorecard(event.target.value, widths.includes(data.width_bp) ? data.width_bp : widths[0]);
  };
  document.querySelector("#scorecard-width").onchange = event => loadScorecard(data.run, Number(event.target.value));
  document.querySelector("#scorecard-period").onchange = event => {
    state.scorecardSplit = event.target.value;
    showScorecard();
    document.querySelector("#scorecard-period").focus();
  };
  document.querySelector("#scorecard-decision-filter").onchange = event => {
    state.scorecardFilter = event.target.value;
    showScorecard();
    document.querySelector("#scorecard-decision-filter").focus();
  };
  if (chartRows.length) {
    const series = [0];
    chartRows.forEach(row => series.push(series.at(-1) + row.stressed_net));
    curveChart(document.querySelector("#scorecard-curve"), series, document.querySelector("#scorecard-curve-detail"),
      index => index ? `${ct(chartRows[index - 1].start_utc)} · ${pnl(series[index])} cumulative` : "Before the first entry");
  }
}

async function loadScorecard(run = "rolling-middle", width = 15) {
  if (state.scorecardLoading) return;
  state.scorecardLoading = true;
  state.scorecardError = "";
  showScorecard();
  try {
    state.scorecard = await api(`/api/scorecard?${new URLSearchParams({run, width})}`);
    state.scorecardSplit = "all";
    state.scorecardFilter = "all";
  } catch (error) {
    state.scorecardError = error.message;
  } finally {
    state.scorecardLoading = false;
    if (route()[0] === "scorecard") showScorecard();
  }
}

function showPaperBook() {
  const portfolio = state.paperBook;
  let content = state.paperBookError ? "" : '<p class="empty section" role="status">Loading the paper portfolio…</p>';
  if (portfolio) {
    const cash = metric("Available paper cash", money(portfolio.cash), `${money(portfolio.starting_cash)} starting cash`);
    const exposure = metric("Open exposure", money(portfolio.open_cost), `${portfolio.open_count} open paper positions at cost`);
    const equity = metric("Book equity at cost", money(portfolio.equity_at_cost), "Cash plus open positions valued at entry cost");
    const pnlStat = metric("Realized P&L", `<span class="${pnlClass(portfolio.realized)}">${pnl(portfolio.realized)}</span>`, `${portfolio.wins} wins · ${portfolio.trade_count - portfolio.open_count} settled positions`);
    const rule = portfolio.strategy;
    content = `<section class="panel section"><div class="panel-head"><div><h2>${rule ? esc(rule.name) : "Strategy pending"}</h2><p class="muted">${esc(portfolio.message)}</p></div>
      <span class="pill ${portfolio.state === "Running" ? "mint" : "amber"}" role="status">${esc(portfolio.state)}</span></div>${forwardRules(portfolio)}
      <p class="source">${portfolio.heartbeat ? `Worker heartbeat ${ct(portfolio.heartbeat)}` : "Paper worker has not been started."}</p></section>
      <div class="grid grid-4 section">${cash}${exposure}${equity}${pnlStat}</div>
      <section class="panel section"><h2>Realized results over time</h2><p class="muted">Includes modeled fees on positions that have reached official settlement.</p>
      ${portfolio.equity_history.length ? chartMarkup("paper-book-curve", "Cumulative paper portfolio realized profit and loss", "short") : '<p class="empty">The chart will begin with the first settled paper position.</p>'}</section>
      <section class="panel section"><div class="panel-head"><div><h2>Paper positions</h2><p class="muted">Most recent 100 positions</p></div><span class="pill">${portfolio.trade_count} total</span></div>
      ${table(["Market", "Strategy", "Side & size", "Model fill", "Fee", "Status", "Net"], portfolio.trades.map(trade => [
        `<span class="mono">${esc(trade.ticker)}</span><br><small>${ct(trade.observed)}</small>`, esc(trade.strategy),
        `${esc(trade.side.toUpperCase())} × ${trade.contracts}`, cents(trade.fill), money(trade.fee),
        trade.outcome ? `Settled ${esc(trade.outcome.toUpperCase())}` : "Open", trade.net == null ? "—" : pnl(trade.net),
      ]), "Paper positions", true)}</section>
      <section class="panel section"><h2>Recent decisions</h2><p class="muted">Entries and skipped windows recorded by the worker.</p>
      ${table(["Market", "Observed", "Strategy", "Decision"], portfolio.decisions.map(entry => [
        `<span class="mono">${esc(entry.ticker)}</span>`, ct(entry.observed), esc(entry.strategy), esc(entry.explanation),
      ]), "Recent paper decisions", true)}</section>`;
  }
  main.innerHTML = `${pageHead("Paper Book", "A $10,000 simulated portfolio for testing strategies against public Kalshi Bitcoin prices.", "Paper trading")}
    <div class="actions"><button class="button" data-action="refresh-paper-book" ${state.paperBookLoading ? "disabled" : ""}>${state.paperBookLoading ? "Refreshing…" : "Refresh book"}</button>
    <a class="button" href="#lab">Explore strategy rules</a><a class="button" href="#scorecard">Check strategy evidence</a></div>
    ${state.paperBookError ? `<p class="alert section" role="alert">${esc(state.paperBookError)}</p>` : ""}${content}${historicalJournalPanel()}`;
  bindHistoricalFilter(showPaperBook);
  if (portfolio?.equity_history.length) {
    const history = portfolio.equity_history;
    const complete = history.length === portfolio.trade_count - portfolio.open_count;
    const series = history.map(item => item.equity - portfolio.starting_cash);
    if (complete) series.unshift(0);
    curveChart(document.querySelector("#paper-book-curve"), series, document.querySelector("#paper-book-curve-detail"),
      index => complete && index === 0 ? "Before the first paper entry"
        : `${ct(history[index - Number(complete)].at)} · ${pnl(series[index])} realized`);
  }
}

async function refreshPaperBook() {
  if (state.paperBookLoading) return;
  state.paperBookLoading = true;
  if (route()[0] === "paper-book") showPaperBook();
  try {
    state.paperBook = await api("/api/paper-book");
    state.paperBookError = "";
  } catch (error) {
    state.paperBookError = error.message;
  } finally {
    state.paperBookLoading = false;
    if (route()[0] === "paper-book") showPaperBook();
    const panel = document.querySelector("#journal-forward");
    if (panel) panel.innerHTML = forwardJournalPanel();
  }
}

async function settlePaper(button) {
  button.disabled = true;
  button.textContent = "Checking…";
  const tickers = [...new Set(state.journal.trades.filter(trade => !trade.outcome && new Date(trade.closes) < new Date()).map(trade => trade.ticker))];
  const outcomes = new Map();
  let unavailable = 0;
  for (const ticker of tickers) {
    try {
      const {result} = await api(`/api/settlement?${new URLSearchParams({ticker})}`);
      if (result) outcomes.set(ticker, result);
    } catch { unavailable++; }
  }
  let count = 0;
  const scored = state.journal.trades.map(trade => {
    const outcome = outcomes.get(trade.ticker);
    if (trade.outcome || !outcome) return trade;
    count++;
    return {...trade, outcome, net: (Number(outcome === trade.side) - trade.fill) * trade.size - trade.fee};
  });
  try {
    storeJournal({...state.journal, trades: scored});
    state.message = count ? `Updated ${count} settled paper ${count === 1 ? "entry" : "entries"}.` : "No new official settlements yet.";
    if (unavailable) state.message += ` ${unavailable} market requests could not be completed.`;
  } catch { state.message = "Browser storage is unavailable for this journal."; }
  if (route()[0] === "journal") showJournal();
}

function exportJson(value, name) {
  const data = new Blob([JSON.stringify(value, null, 2)], {type: "application/json"});
  const url = URL.createObjectURL(data);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function render() {
  const [page, parameter] = route();
  document.querySelector("#navigation").innerHTML = navigation.map(([id, name, icon]) =>
    `<a href="#${id}" ${page === id ? 'aria-current="page"' : ""}><span class="nav-icon" aria-hidden="true">${icon}</span>${name}</a>`).join("");
  document.querySelector("#breadcrumb").innerHTML = `Research <span>/</span> ${navigation.find(([id]) => id === page)[1]}`;
  if (page === "scorecard") {
    const [run, width] = parameter.split("/");
    const requested = /^[a-z0-9-]+$/.test(run) && /^\d+$/.test(width);
    const switching = requested && (state.scorecard?.run !== run || state.scorecard?.width_bp !== Number(width));
    if ((!state.scorecard || switching) && !state.scorecardError && !state.scorecardLoading) {
      if (requested) loadScorecard(run, Number(width));
      else loadScorecard();
    }
    else showScorecard();
    return;
  }
  if (!state.data) {
    main.innerHTML = state.error ? `<p class="alert" role="alert">${esc(state.error)}</p>` : '<p class="empty" role="status">Loading the research archive…</p>';
    return;
  }
  ({overview: showOverview, reports: showReports, charts: showCharts, events: showEvents,
    backtests: showBacktests, lab: showLab, journal: showJournal, "paper-book": showPaperBook, live: showLive})[page](parameter);
  if (page === "live" && !state.live && !state.liveLoading && !state.liveError) refreshLive();
  if (["journal", "paper-book"].includes(page) && !state.historicalJournal && !state.historicalJournalLoading && !state.historicalJournalError) loadHistoricalJournal();
  if (["paper-book", "journal"].includes(page) && !state.paperBookLoading) refreshPaperBook();
}

document.addEventListener("click", event => {
  const control = event.target.closest("[data-action]");
  if (!control) return;
  const action = control.dataset.action;
  switch (action) {
    case "close-detail": dialog.close(); break;
    case "chart-rates": state.chartMode = "rates"; showCharts(); break;
    case "chart-lift": state.chartMode = "lift"; showCharts(); break;
    case "event-detail": eventDetail(Number(control.dataset.index)); break;
    case "trade-detail": tradeDetail(Number(control.dataset.index)); break;
    case "lab-from-backtest": state.lab = {...state.backtest}; location.hash = `lab/${state.lab.dataset}`; break;
    case "active-filter": {
      const form = document.querySelector("#lab-form");
      form.elements.minimum.value = state.data.hourly_summary.activity_threshold_bp.toFixed(2);
      form.requestSubmit();
      break;
    }
    case "reset-lab": state.lab = {...defaultConfig, dataset: state.lab.dataset}; showLab(""); break;
    case "save-strategy": openSaveStrategy(); break;
    case "refresh-live": refreshLive(); break;
    case "check-account": checkAccount(); break;
    case "refresh-paper-book": refreshPaperBook(); break;
    case "settle-paper": settlePaper(control); break;
    case "export-journal": exportJson({...state.journal, forward: state.paperBook}, "bitcoin-paper-journal.json"); break;
    case "export-historical-journal": exportJson(state.historicalJournal, "bitcoin-historical-journal.json"); break;
    case "retry-historical-journal": loadHistoricalJournal(); break;
    case "refresh-scorecard": loadScorecard(); break;
    case "scorecard-width": loadScorecard(state.scorecard.run, Number(control.dataset.width)); break;
    case "scorecard-decision": scorecardReview(Number(control.dataset.index)); break;
    case "scorecard-export": exportJson(state.scorecard, `bitcoin-${state.scorecard.run}-${state.scorecard.width_bp}bp.json`); break;
  }
});

dialog.addEventListener("close", () => { state.dialogLoad++; });
window.addEventListener("hashchange", () => {
  if (dialog.open) dialog.close();
  if (route()[0] !== "journal") state.message = "";
  render();
  window.scrollTo(0, 0);
});
setInterval(updateCountdown, 1000);
setInterval(() => { if (route()[0] === "live" && !document.hidden) refreshLive(); }, 30_000);
setInterval(() => { if (["paper-book", "journal"].includes(route()[0]) && !document.hidden) refreshPaperBook(); }, 15_000);

try {
  [state.data, state.reports] = await Promise.all([api("/api/research"), api("/api/reports")]);
} catch (error) {
  state.error = `The local research archive could not load. ${error.message}`;
}
render();
