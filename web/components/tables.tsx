import { useState } from "react";
import {
  ArrowRight,
  Download,
  Search,
  ChevronRight,
  ScanLine,
} from "lucide-react";
import {
  Context,
  Page,
  Row,
  Score,
  Select,
  State,
  Grid,
  Pager,
  SKU,
  Dialog,
  useData,
  fmt,
  usd,
  day,
} from "./shared";

export function Queue({
  ctx,
  preview = false,
}: {
  ctx: Context;
  preview?: boolean;
}) {
  const [offset, set] = useState(0),
    limit = preview ? 5 : 10;
  const { data, error } = useData<Page>(
    ctx.base +
      "search-queue?week_of=" +
      ctx.week +
      "&limit=" +
      limit +
      "&offset=" +
      offset,
  );
  if (!data) return <State error={error} />;
  return (
    <div className="queue">
      <Grid
        headers={[
          "Product",
          "SKU",
          "Priority",
          "Expected",
          "Verified",
          "Missing",
          "Value",
          "",
        ]}
        rows={data.records.map((r) => [
          <button className="item" onClick={() => ctx.open(String(r.sku))}>
            {r.product}
          </button>,
          <code>{r.sku}</code>,
          <span className={"pill p" + r.priority}>
            <i />P{r.priority}
          </span>,
          r.on_hand,
          r.verified_units,
          <b className="red">{r.pending}</b>,
          usd(Number(r.variance_value)),
          <button
            className="plain"
            aria-label={"History of " + r.sku}
            onClick={() => ctx.open(String(r.sku))}
          >
            <ChevronRight size={17} />
          </button>,
        ])}
      />
      {!preview && <Pager page={data} offset={offset} set={set} />}
    </div>
  );
}
export function DownloadLinks({ ctx }: { ctx: Context }) {
  return (
    <div className="flex downloads">
      {["en", "es"].map((lang) => (
        <a
          className="btn"
          key={lang}
          href={
            "/api/" +
            ctx.base +
            "search-queue.csv?week_of=" +
            ctx.week +
            "&language=" +
            lang
          }
          download
        >
          <Download size={15} />
          CSV · {lang.toUpperCase()}
        </a>
      ))}
    </div>
  );
}
export function ProductDialog({
  ctx,
  sku,
  close,
}: {
  ctx: Context;
  sku: string;
  close: () => void;
}) {
  const { data, error } = useData<Page>(
    ctx.base +
      "reconciliation/history/" +
      encodeURIComponent(sku) +
      "?limit=100",
  );
  const rows = data?.records.filter((r) => String(r.week_of) <= ctx.week);
  const first = rows?.[0];
  return (
    <Dialog close={close} title={String(first?.product || sku)}>
      <p className="sub">
        {sku} · Count history through {day(ctx.week)}
      </p>
      {!rows ? (
        <State error={error} />
      ) : (
        <>
          {first && (
            <div className="summary">
              {[
                "Expected",
                "Verified",
                Number(first.pending) < 0 ? "Surplus" : "Pending",
              ].map((t, i) => (
                <div key={t}>
                  <small>{t}</small>
                  <b>
                    {
                      [
                        first.on_hand,
                        first.verified_units,
                        Math.abs(Number(first.pending)),
                      ][i]
                    }
                  </b>
                </div>
              ))}
            </div>
          )}
          <Grid
            headers={["Week", "Initial", "Verified", "Gap", "Status"]}
            rows={rows.map((r) => [
              day(String(r.week_of), false),
              r.initial_units,
              r.verified_units,
              r.pending,
              r.transition,
            ])}
          />
          <p className="sub">
            Positive gaps are missing units. Negative gaps are surpluses.
          </p>
        </>
      )}
    </Dialog>
  );
}
export function Records({ ctx, view }: { ctx: Context; view: string }) {
  const [offset, set] = useState(0),
    [input, edit] = useState(""),
    [q, search] = useState(""),
    [filter, choose] = useState("");
  const orders = view === "Orders",
    products = view === "Products";
  const choices = orders
    ? ["processing", "delayed", "shipped", "cancelled", "delivered"]
    : [
        "short",
        "over",
        "balanced",
        "new",
        "repeated",
        "reversed",
        "resolved",
        "review_record",
      ];
  const params = new URLSearchParams({ offset: String(offset), limit: "10" });
  if (!orders) params.set("week_of", ctx.week);
  if (q)
    params.set(
      orders
        ? q.toLowerCase().startsWith("so-")
          ? "order_id"
          : "customer"
        : products && !q.includes("-")
          ? "product_name"
          : "sku",
      q,
    );
  if (filter)
    params.set(
      orders
        ? "status"
        : filter === "review_record"
          ? "action"
          : choices.slice(0, 3).includes(filter)
            ? "direction"
            : "transition",
      filter,
    );
  if (!products && !orders && !filter && !q) params.set("min_weeks", "1");
  const { data, error } = useData<Page>(
    ctx.base +
      (orders ? "orders" : products ? "inventory" : "reconciliation") +
      "?" +
      params,
  );
  const headers = orders
    ? ["Order", "Customer", "Ordered", "Promised", "Status", "Details"]
    : products
      ? [
          "SKU",
          "Product",
          "On hand",
          "Reserved",
          "Available",
          "Verified",
          "Gap",
        ]
      : ["SKU", "Product", "Gap", "Status", "Weeks", "Action", "Value"];
  const [detail, show] = useState<Row | null>(null);
  return (
    <section className="card">
      <div className="row pad toolbar">
        <form
          className="lookup"
          onSubmit={(e) => {
            e.preventDefault();
            search(input.trim());
            set(0);
          }}
        >
          <input
            type="search"
            aria-label="Search records"
            maxLength={120}
            placeholder={
              orders
                ? "Order ID or customer"
                : products
                  ? "SKU or product name"
                  : "Exact SKU"
            }
            value={input}
            onChange={(e) => {
              edit(e.target.value);
              if (!e.target.value) {
                search("");
                set(0);
              }
            }}
          />
          <button className="plain" aria-label="Run search">
            <Search size={18} />
          </button>
        </form>
        {!products && (
          <Select
            label="Filter records"
            value={filter}
            change={(v) => {
              choose(v);
              set(0);
            }}
          >
            <option value="">
              {orders ? "All statuses" : "Open discrepancies"}
            </option>
            {choices.map((x) => (
              <option value={x} key={x}>
                {x.replace("_", " ")}
              </option>
            ))}
          </Select>
        )}
        {products && (
          <span className="sub">Select a SKU for weekly history</span>
        )}
      </div>
      {!data ? (
        <State error={error} />
      ) : (
        <>
          <Grid
            headers={headers}
            rows={data.records.map((r) => {
              const sku = <SKU open={ctx.open} sku={String(r.sku)} />;
              if (orders)
                return [
                  r.order_id,
                  r.customer,
                  day(String(r.ordered_on)),
                  day(String(r.promised_on)),
                  <span className="pill">{r.status}</span>,
                  <button className="link" onClick={() => show(r)}>
                    Details <ArrowRight size={15} />
                  </button>,
                ];
              return products
                ? [
                    sku,
                    r.product,
                    r.on_hand,
                    r.reserved,
                    r.available,
                    r.verified_units,
                    r.pending,
                  ]
                : [
                    sku,
                    r.product,
                    <b className={Number(r.pending) > 0 ? "red" : ""}>
                      {r.pending}
                    </b>,
                    <span className="pill">{r.transition}</span>,
                    r.consecutive_weeks,
                    String(r.action).replaceAll("_", " "),
                    usd(Number(r.variance_value)),
                  ];
            })}
          />
          <Pager page={data} offset={offset} set={set} />
        </>
      )}
      {detail && (
        <Dialog title={String(detail.order_id)} close={() => show(null)}>
          <p>
            {detail.customer} · {detail.status}
          </p>
          <Grid
            headers={["SKU", "Product", "Quantity"]}
            rows={(detail.items as unknown as Row[]).map((i) => [
              i.sku,
              i.product,
              i.quantity,
            ])}
          />
          {detail.delay_reason && <p>{detail.delay_reason}</p>}
        </Dialog>
      )}
    </section>
  );
}
export function Sessions({ ctx }: { ctx: Context }) {
  const [kind, select] = useState("full"),
    [offset, set] = useState(0);
  const cut = "?week_of=" + ctx.week;
  const sessions = useData<Page>(ctx.base + "sessions" + cut);
  const imports = useData<Page>(ctx.base + "imports" + cut);
  const readings = useData<Page>(
    ctx.base +
      "readings" +
      cut +
      "&kind=" +
      kind +
      "&limit=10&offset=" +
      offset,
  );
  if (!sessions.data || !imports.data)
    return <State error={sessions.error || imports.error} />;
  return (
    <>
      <div className="sessions">
        {sessions.data.records.map((r) => {
          const imported = imports.data?.records.find((x) => x.kind === r.kind);
          return (
            <button
              key={String(r.kind)}
              className={"card session " + (kind === r.kind ? "selected" : "")}
              onClick={() => {
                select(String(r.kind));
                set(0);
              }}
            >
              <ScanLine />
              <div>
                <b>{r.kind === "full" ? "Full count" : "Targeted search"}</b>
                <small>
                  {imported
                    ? imported.session_id +
                      " · " +
                      imported.unique_tags +
                      " tags · " +
                      imported.total_reads +
                      " reads"
                    : "Generated session · " + day(ctx.week)}
                </small>
              </div>
            </button>
          );
        })}
      </div>
      <section className="card">
        <h2 className="pad">Tag observations</h2>
        {readings.data ? (
          <>
            <Grid
              headers={["EPC", "SKU", "Unit", "Read count", "Peak signal"]}
              rows={readings.data.records.map((r) => [
                <code>{r.epc}</code>,
                <SKU sku={String(r.sku)} open={ctx.open} />,
                r.unit_id,
                r.read_count,
                r.peak_rssi == null ? "—" : r.peak_rssi + " dBm",
              ])}
            />
            <Pager page={readings.data} offset={offset} set={set} />
          </>
        ) : (
          <State error={readings.error} />
        )}
      </section>
    </>
  );
}
export function Reports({ ctx }: { ctx: Context }) {
  const { data: s, error } = useData<Score>(
    ctx.base + "scorecard?week_of=" + ctx.week,
  );
  if (!s) return <State error={error} />;
  return (
    <>
      <div className="card row pad">
        <div>
          <h2>Physical search list</h2>
          <p className="sub">
            {fmt(s.search_lines)} items · English or Spanish
          </p>
        </div>
        <DownloadLinks ctx={ctx} />
      </div>
      <section className="card">
        <div className="row pad">
          <h2>Weekly scorecard</h2>
          <button onClick={() => window.print()}>Print report</button>
        </div>
        <Grid
          headers={["Measure", "Result"]}
          rows={Object.entries(s)
            .filter(([k]) => !["week_of", "store_id"].includes(k))
            .map(([k, v]) => [
              k.replaceAll("_", " "),
              k.includes("value") ? usd(Number(v)) : fmt(Number(v)),
            ])}
        />
      </section>
    </>
  );
}
