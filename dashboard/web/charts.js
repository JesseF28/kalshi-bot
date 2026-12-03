const GREEN = "#157866";
const GRAY = "#b0beb7";
const ORANGE = "#b45536";
const INK = "#284b3f";
const GRID = "#e3ebe5";
const observers = new Map();

export const pct = (value, digits = 1) => `${(value * 100).toFixed(digits)}%`;
export const hourLabel = hour => `${hour % 12 || 12} ${hour < 12 ? "AM" : "PM"}`;

function mount(canvas, draw, describe, output, length, initial = -1) {
  if (!canvas || !length) return;
  let selected = initial;
  let hit = () => -1;
  const repaint = () => {
    if (!canvas.isConnected) return;
    const {width, height} = canvas.getBoundingClientRect();
    if (!width || !height) return;
    const scale = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext("2d");
    ctx.scale(scale, scale);
    ctx.font = "12px Segoe UI, sans-serif";
    hit = draw(ctx, width, height, selected);
    if (output && selected >= 0) output.textContent = describe(selected);
  };
  const select = index => {
    if (index < 0 || index >= length || index === selected) return;
    selected = index;
    repaint();
  };
  canvas.onpointermove = event => select(hit(event.offsetX));
  canvas.onpointerdown = event => select(hit(event.offsetX));
  canvas.onkeydown = event => {
    if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    const next = selected + (event.key === "ArrowLeft" ? -1 : 1);
    select(Math.max(0, Math.min(length - 1, next)));
  };
  observers.get(canvas)?.disconnect();
  for (const [element, observer] of observers) {
    if (!element.isConnected) {
      observer.disconnect();
      observers.delete(element);
    }
  }
  const observer = new ResizeObserver(repaint);
  observers.set(canvas, observer);
  observer.observe(canvas);
  repaint();
}

function scaleChart(ctx, width, height, minimum, maximum, tick, margin = 51) {
  const left = margin;
  const bottom = height - 29;
  const top = 12;
  const right = width - 12;
  const yrange = maximum - minimum || 1;
  const y = value => bottom - (value - minimum) / yrange * (bottom - top);
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let step = 0; step <= 4; step++) {
    const value = minimum + yrange * step / 4;
    ctx.strokeStyle = GRID;
    ctx.beginPath();
    ctx.moveTo(left, y(value));
    ctx.lineTo(right, y(value));
    ctx.stroke();
    ctx.fillStyle = INK;
    ctx.fillText(tick(value), left - 7, y(value));
  }
  return {left, right, bottom, top, y};
}

export function hourlyChart(canvas, rows, output, mode = "rates") {
  const peak = rows.reduce((best, row, index) => row.lift > rows[best].lift ? index : best, 0);
  const explain = index => {
    const row = rows[index];
    return `${hourLabel(row.hour_ct)} CT · ${pct(row.active_rate)} active vs ${pct(row.inactive_rate)} inactive · ${row.active_n} active windows · ${(row.lift * 100).toFixed(1)} pp lift (${(row.lift_low * 100).toFixed(1)} to ${(row.lift_high * 100).toFixed(1)})`;
  };
  mount(canvas, (ctx, width, height, selected) => {
    const lift = mode === "lift";
    const bottomValue = lift ? Math.min(-.05, ...rows.map(row => row.lift_low)) : 0;
    const topValue = lift ? .6 : .4;
    const {left, right, top, bottom, y} = scaleChart(ctx, width, height, bottomValue, topValue,
      value => lift ? `${Math.round(value * 100)} pp` : pct(value, 0));
    const slot = (right - left) / rows.length;
    if (selected >= 0) {
      ctx.fillStyle = "#eaf5ee";
      ctx.fillRect(left + slot * selected, top, slot, bottom - top);
    }
    rows.forEach((row, index) => {
      const x = left + slot * (index + .5);
      if (lift) {
        ctx.fillStyle = index === peak ? ORANGE : GREEN;
        ctx.fillRect(x - slot * .26, y(row.lift), slot * .52, y(0) - y(row.lift));
        ctx.strokeStyle = INK;
        ctx.beginPath();
        ctx.moveTo(x, y(row.lift_low));
        ctx.lineTo(x, y(row.lift_high));
        ctx.stroke();
      } else {
        ctx.fillStyle = GRAY;
        ctx.fillRect(x - slot * .39, y(row.inactive_rate), slot * .35, bottom - y(row.inactive_rate));
        ctx.fillStyle = index === peak ? ORANGE : GREEN;
        ctx.fillRect(x + slot * .04, y(row.active_rate), slot * .35, bottom - y(row.active_rate));
      }
      if (width > 890 || index % (width > 460 ? 2 : 4) === 0) {
        ctx.textAlign = "center";
        ctx.fillStyle = INK;
        ctx.fillText(hourLabel(row.hour_ct).replace(" ", ""), x, bottom + 16);
      }
    });
    return x => Math.floor((x - left) / slot);
  }, explain, output, rows.length, peak);
}

export function curveChart(canvas, series, output, describe) {
  mount(canvas, (ctx, width, height, selected) => {
    const maximum = Math.max(.1, ...series);
    const minimum = Math.min(-.1, ...series);
    const {left, right, bottom, y} = scaleChart(ctx, width, height, minimum, maximum,
      value => `$${value.toFixed(2)}`, 63);
    const step = (right - left) / Math.max(series.length - 1, 1);
    ctx.strokeStyle = GREEN;
    ctx.lineWidth = 2;
    ctx.beginPath();
    series.forEach((value, index) => {
      if (index === 0) ctx.moveTo(left, y(value));
      else ctx.lineTo(left + index * step, y(value));
    });
    ctx.stroke();
    if (selected >= 0) {
      ctx.fillStyle = ORANGE;
      ctx.beginPath();
      ctx.arc(left + selected * step, y(series[selected]), 4, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = INK;
    ctx.textAlign = "left";
    ctx.fillText("Start", left, bottom + 17);
    ctx.textAlign = "right";
    ctx.fillText(`${series.length - 1} entries`, right, bottom + 17);
    return x => Math.round((x - left) / step);
  }, describe, output, series.length, series.length - 1);
}

const candleTime = new Intl.DateTimeFormat("en-US", {timeZone: "America/Chicago", hour: "numeric", minute: "2-digit"});
const price = new Intl.NumberFormat("en-US", {maximumFractionDigits: 0});

export function candleChart(canvas, bars, center, output) {
  const time = new Date(center).getTime();
  const marker = bars.findLastIndex(bar => new Date(bar.timestamp_utc).getTime() <= time);
  const describe = index => {
    const bar = bars[index];
    return `${candleTime.format(new Date(bar.timestamp_utc))} CT · Open $${price.format(bar.open)} · High $${price.format(bar.high)} · Low $${price.format(bar.low)} · Close $${price.format(bar.close)}`;
  };
  mount(canvas, (ctx, width, height, selected) => {
    const low = Math.min(...bars.map(bar => bar.low));
    const high = Math.max(...bars.map(bar => bar.high));
    const pad = Math.max((high - low) * .08, 1);
    const {left, right, top, bottom, y} = scaleChart(ctx, width, height, low - pad, high + pad,
      value => `$${price.format(value)}`, 77);
    const step = (right - left) / bars.length;
    const column = index => left + (index + .5) * step;
    if (marker >= 0) {
      ctx.fillStyle = "#faeadf";
      ctx.fillRect(column(marker) - step / 2, top, step, bottom - top);
    }
    bars.forEach((bar, index) => {
      const x = column(index);
      ctx.strokeStyle = ctx.fillStyle = bar.close >= bar.open ? GREEN : ORANGE;
      ctx.beginPath();
      ctx.moveTo(x, y(bar.high));
      ctx.lineTo(x, y(bar.low));
      ctx.stroke();
      ctx.fillRect(x - step * .30, Math.min(y(bar.open), y(bar.close)), step * .60,
        Math.max(1.5, Math.abs(y(bar.open) - y(bar.close))));
      if (index % (width < 550 ? 8 : 4) === 0) {
        ctx.textAlign = "center";
        ctx.fillStyle = INK;
        ctx.fillText(candleTime.format(new Date(bar.timestamp_utc)), x, bottom + 16);
      }
    });
    if (selected >= 0) {
      ctx.strokeStyle = INK;
      ctx.strokeRect(column(selected) - step * .48, top, step * .96, bottom - top);
    }
    return x => Math.floor((x - left) / step);
  }, describe, output, bars.length, marker);
}
