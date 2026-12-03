const chicago = new Intl.DateTimeFormat("en-GB", {
  timeZone: "America/Chicago", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

export function localParts(utc) {
  const fields = Object.fromEntries(chicago.formatToParts(new Date(utc)).map(({type, value}) => [type, value]));
  return {day: `${fields.year}-${fields.month}-${fields.day}`, hour: Number(fields.hour), minute: Number(fields.minute)};
}

export const defaultConfig = {
  dataset: "moss", rule: "Moss v1.0.28", lag: "1", hour: "all", minimum: "", maxAsk: "",
  from: "", to: "", extraFee: 0, slippage: 0, size: 1, removeBestDay: false, removeBestTrade: false,
};

export function validConfig(replays, proposed) {
  const config = {...defaultConfig, ...proposed};
  if (!Object.hasOwn(replays, config.dataset)) config.dataset = "moss";
  const plans = replays[config.dataset].rules;
  if (!Object.hasOwn(plans, config.lag)) config.lag = Object.keys(plans)[0];
  const rules = plans[config.lag];
  if (!Object.hasOwn(rules, config.rule)) {
    config.rule = Object.keys(rules).find(name => /moss|fade/i.test(name) && !/reversal/i.test(name)) ?? Object.keys(rules)[0];
  }
  return config;
}

export function feeFor(ask, size, feeRate = .07, step = .0001) {
  const debit = ask * size;
  const total = Math.ceil((debit + feeRate * debit * (1 - ask)) / step - 1e-8) * step;
  return Math.max(0, total - debit);
}

export function scoreReplay(replay, config) {
  const scored = [];
  let inScope = 0;
  let skipped = 0;
  for (const trade of replay.trades) {
    const {hour, day} = localParts(trade.open_utc);
    if (config.hour !== "all" && hour !== Number(config.hour)) continue;
    if ((config.from && day < config.from) || (config.to && day > config.to)) continue;
    if (config.minimum !== "" && (trade.activity_bp == null || trade.activity_bp < Number(config.minimum))) continue;
    inScope++;
    const side = trade.signals[config.rule];
    const quote = trade.quotes[config.lag];
    const ask = side && quote?.[`${side}_ask`];
    if (typeof ask !== "number" || (config.maxAsk !== "" && ask * 100 > Number(config.maxAsk))) {
      skipped++;
      continue;
    }
    const fill = ask + Number(config.slippage) / 100;
    if (fill >= 1) {
      skipped++;
      continue;
    }
    const win = side === trade.result;
    const cost = feeFor(fill, config.size, replay.fee_rate, replay.fee_rounding_dollars)
      + Number(config.extraFee) * config.size / 100;
    scored.push({...trade, day, side, ask, fill, cost, win,
      observed: quote.observed_at_utc, net: (Number(win) - fill) * config.size - cost});
  }
  let rows = scored;
  const removed = [];
  if (config.removeBestDay && rows.length) {
    const daily = new Map();
    for (const row of rows) daily.set(row.day, (daily.get(row.day) ?? 0) + row.net);
    const [bestDay, net] = [...daily].sort((left, right) => right[1] - left[1])[0];
    if (net > 0) {
      rows = rows.filter(row => row.day !== bestDay);
      removed.push(`Removed ${scored.length - rows.length} entries on ${bestDay} CT.`);
    }
  }
  if (config.removeBestTrade && rows.length) {
    const winner = rows.reduce((best, row) => row.net > best.net ? row : best);
    if (winner.net > 0) {
      rows = rows.filter(row => row !== winner);
      removed.push(`Removed ${winner.ticker}.`);
    }
  }
  const curve = [0];
  let peak = 0;
  let drawdown = 0;
  for (const row of rows) {
    const current = curve.at(-1) + row.net;
    curve.push(current);
    peak = Math.max(peak, current);
    drawdown = Math.max(drawdown, peak - current);
  }
  const net = curve.at(-1);
  return {rows, inScope, skipped, removed, curve, net, drawdown,
    wins: rows.filter(row => row.win).length, mean: rows.length ? net / rows.length / config.size : null};
}
