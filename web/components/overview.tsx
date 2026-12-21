import { useState } from "react";
import {
  ArrowDownRight,
  ArrowUpRight,
  ArrowRight,
  Minus,
  PackageMinus,
  PackagePlus,
  CircleCheckBig,
  Wallet,
} from "lucide-react";
import {
  Context,
  Metric,
  Trend,
  Score,
  Select,
  State,
  fmt,
  usd,
  day,
  useData,
} from "./shared";
import { Queue } from "./tables";

const colors = ["#365df1", "#11a78c", "#f4ac43", "#9671ec", "#ec6775"];
const stats = [
  ["short_units", "Short units", PackageMinus, "#395de6"],
  ["over_units", "Surplus units", PackagePlus, "#c57a0a"],
  ["resolved_lines", "Resolved cases", CircleCheckBig, "#0b9376"],
  ["gross_value", "Variance value", Wallet, "#8052dc"],
] as const;
function curve(
  data: number[],
  width: number,
  height: number,
  min = Math.min(...data),
  max = Math.max(...data),
) {
  const step = width / Math.max(data.length - 1, 1);
  const y = (v: number) =>
    max === min ? height / 2 : (height * (max - v)) / (max - min);
  return data
    .map((v, i) =>
      !i
        ? "M0 " + y(v)
        : " C" +
          (i - 0.6) * step +
          " " +
          y(data[i - 1]) +
          " " +
          (i - 0.4) * step +
          " " +
          y(v) +
          " " +
          i * step +
          " " +
          y(v),
    )
    .join("");
}
function Metrics({ series, score }: { series: Trend[]; score: Score }) {
  return (
    <div className="metrics">
      {stats.map(([key, label, Icon, color]) => {
        const numbers = series.map((r) => r[key]),
          prev = numbers.at(-2),
          diff = prev ? (100 * (score[key] - prev)) / prev : null;
        const Change = diff
          ? diff > 0
            ? ArrowUpRight
            : ArrowDownRight
          : Minus;
        return (
          <section className="card metric" key={key}>
            <div className="flex">
              <span
                className="tint"
                style={{ color, background: color + "14" }}
              >
                <Icon size={18} />
              </span>
              {label}
            </div>
            <strong>
              {key === "gross_value" ? usd(score[key]) : fmt(score[key])}
            </strong>
            <div className="flex comparison">
              {diff === null ? (
                <span>No comparison</span>
              ) : (
                <>
                  <b
                    className={
                      !diff
                        ? ""
                        : diff > 0 === (key === "resolved_lines")
                          ? "good"
                          : "bad"
                    }
                  >
                    <Change size={14} />
                    {Math.abs(diff).toFixed(1)}%
                  </b>
                  vs last week
                </>
              )}
            </div>
            {numbers.length > 1 && (
              <svg className="spark" viewBox="0 -3 78 40" aria-hidden>
                <defs>
                  <linearGradient id={key} x1="0" x2="0" y1="0" y2="1">
                    <stop stopColor={color} stopOpacity=".18" />
                    <stop offset="1" stopColor={color} stopOpacity="0" />
                  </linearGradient>
                </defs>
                <path
                  d={curve(numbers, 78, 28) + " L78 38 H0Z"}
                  fill={"url(#" + key + ")"}
                />
                <path
                  d={curve(numbers, 78, 28)}
                  stroke={color}
                  strokeWidth="1.9"
                  fill="none"
                />
              </svg>
            )}
          </section>
        );
      })}
    </div>
  );
}
export function Activity({ series }: { series: Trend[] }) {
  const [span, setSpan] = useState("12"),
    [hover, setHover] = useState<number | null>(null);
  const rows = series.slice(-Number(span)),
    keys: Metric[] = ["new_lines", "resolved_lines"];
  const numbers = rows.flatMap((r) => keys.map((k) => r[k]));
  const lo = Math.min(...numbers),
    hi = Math.max(...numbers);
  const step = Math.max(
    1,
    Math.ceil((hi - lo + 1) / 4 / (hi > 100 ? 10 : 1)) * (hi > 100 ? 10 : 1),
  );
  const min = Math.max(0, Math.floor(lo / step) * step),
    max = min + step * Math.max(4, Math.ceil((hi - min) / step));
  const lines = Array.from(
    { length: 1 + (max - min) / step },
    (_, i) => max - i * step,
  );
  return (
    <section className="card chart">
      <div className="row">
        <h2>Discrepancy trends</h2>
        <Select
          label="Trend period"
          value={span}
          change={(v) => {
            setHover(null);
            setSpan(v);
          }}
        >
          {[12, 8, 4].map((n) => (
            <option key={n} value={n}>
              Last {n} weeks
            </option>
          ))}
        </Select>
      </div>
      <div className="flex legend">
        <span>
          <i />
          New cases
        </span>
        <span>
          <i style={{ background: colors[1] }} />
          Resolved
        </span>
      </div>
      {rows.length < 2 ? (
        <State empty="Another completed week is needed to show a trend." />
      ) : (
        <div className="plot" onMouseLeave={() => setHover(null)}>
          {lines.map((v, i) => (
            <div
              key={v}
              className="gridline"
              style={{ top: (i * 100) / (lines.length - 1) + "%" }}
            >
              <span>{v}</span>
            </div>
          ))}
          <svg viewBox="0 0 600 184" preserveAspectRatio="none" aria-hidden>
            {keys.map((key, i) => {
              const path = curve(
                rows.map((r) => r[key]),
                600,
                184,
                min,
                max,
              );
              return (
                <g key={key}>
                  <defs>
                    <linearGradient id={key} x1="0" x2="0" y1="0" y2="1">
                      <stop stopColor={colors[i]} stopOpacity=".15" />
                      <stop
                        offset="1"
                        stopColor={colors[i]}
                        stopOpacity=".01"
                      />
                    </linearGradient>
                  </defs>
                  <path d={path + " L600 184 H0Z"} fill={"url(#" + key + ")"} />
                  <path
                    d={path}
                    fill="none"
                    stroke={colors[i]}
                    strokeWidth="2.6"
                    vectorEffect="non-scaling-stroke"
                  />
                </g>
              );
            })}
          </svg>
          {rows.map((r, i) => {
            const x = (i * 100) / (rows.length - 1) + "%";
            return (
              <div className="point" key={r.week_of} style={{ left: x }}>
                {keys.map((k, j) => (
                  <i
                    key={k}
                    style={{
                      top: ((max - r[k]) / (max - min)) * 100 + "%",
                      background: colors[j],
                    }}
                  />
                ))}
                <button
                  aria-label={
                    day(r.week_of) +
                    ", " +
                    r.new_lines +
                    " new, " +
                    r.resolved_lines +
                    " resolved"
                  }
                  onFocus={() => setHover(i)}
                  onBlur={() => setHover(null)}
                  onMouseEnter={() => setHover(i)}
                  onClick={() => setHover(i)}
                  style={{ width: 100 / (rows.length - 1) + "cqw" }}
                />
                {(i === rows.length - 1 ||
                  i === 0 ||
                  (i % 2 === 0 && i !== rows.length - 2)) && (
                  <small
                    className={
                      i === 0 ||
                      i === rows.length - 1 ||
                      (i % 4 === 0 && i < rows.length - 2)
                        ? ""
                        : "wideLabel"
                    }
                  >
                    {day(r.week_of, false)}
                  </small>
                )}
                {hover === i && (
                  <div
                    className="tip"
                    style={i > rows.length / 2 ? { right: 4 } : { left: 4 }}
                  >
                    <b>{day(r.week_of)}</b>
                    <br />
                    {r.new_lines} new
                    <br />
                    {r.resolved_lines} resolved
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
function Breakdown({ score: s }: { score: Score }) {
  const slices = [
    ["New", s.new_lines],
    ["Resolved", s.resolved_lines],
    ["Repeated", s.repeated_lines],
    ["Reversed", s.reversed_lines],
    ["Baseline", s.baseline_lines],
  ] as const;
  const total = slices.reduce((n, [, v]) => n + v, 0);
  let start = 0;
  return (
    <section className="card breakdown">
      <h2>Case breakdown</h2>
      <div className="ringbox">
        <div className="ring">
          <svg viewBox="0 0 120 120" aria-hidden>
            <circle
              cx="60"
              cy="60"
              r="50"
              stroke="#f2f4f9"
              strokeWidth="13"
              fill="none"
            />
            {slices.map(([key, val], i) => {
              const len = (val / (total || 1)) * 100;
              const offset = start;
              start += len;
              return val ? (
                <circle
                  key={key}
                  cx="60"
                  cy="60"
                  r="50"
                  fill="none"
                  stroke={colors[i]}
                  strokeWidth="13"
                  pathLength="100"
                  strokeDasharray={Math.max(len * 0.6, len - 0.65) + " 100"}
                  strokeDashoffset={-offset}
                  transform="rotate(-90 60 60)"
                />
              ) : null;
            })}
          </svg>
          <div>
            <strong>{fmt(total)}</strong>
            <span>Total cases</span>
          </div>
        </div>
        <div className="slices">
          {slices.map(([key, val], i) =>
            i < 3 || val ? (
              <div className="flex" key={key}>
                <i style={{ background: colors[i] }} />
                {key}
                <b>{fmt(val)}</b>
                <span>{((val / (total || 1)) * 100).toFixed(1)}%</span>
              </div>
            ) : null,
          )}
        </div>
      </div>
    </section>
  );
}
export function Overview({ ctx }: { ctx: Context }) {
  const s = useData<Score>(ctx.base + "scorecard?week_of=" + ctx.week);
  const t = useData<Trend[]>(ctx.base + "trend?week_of=" + ctx.week);
  if (!s.data || !t.data) return <State error={s.error || t.error} />;
  return (
    <>
      <Metrics score={s.data} series={t.data} />
      <div className="charts">
        <Activity series={t.data} />
        <Breakdown score={s.data} />
      </div>
      <section className="card">
        <div className="row pad">
          <h2>
            Search queue{" "}
            <span className="count">{fmt(s.data.search_lines)}</span>
          </h2>
          <button className="link" onClick={() => ctx.go("Search queue")}>
            View all <ArrowRight size={16} />
          </button>
        </div>
        <Queue ctx={ctx} preview />
      </section>
    </>
  );
}
