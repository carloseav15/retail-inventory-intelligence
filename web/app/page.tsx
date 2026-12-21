"use client";
import { useEffect, useState } from "react";
import {
  LayoutGrid,
  Boxes,
  ShoppingBag,
  ScanLine,
  TriangleAlert,
  ListChecks,
  ChartNoAxesCombined,
  Sparkles,
  ShieldCheck,
  Menu,
  ChevronRight,
  CalendarDays,
  Store as Shop,
  Database,
  PanelLeft,
  X,
  ArrowUpRight,
} from "lucide-react";
import {
  Context,
  Page,
  State,
  Store,
  View,
  Select,
  day,
  useData,
  Grid,
} from "../components/shared";
import { Overview } from "../components/overview";
import {
  ProductDialog,
  Queue,
  Records,
  Reports,
  Sessions,
  DownloadLinks,
} from "../components/tables";
import { Assistant } from "../components/assistant";

const nav = {
  Overview: LayoutGrid,
  Products: Boxes,
  Orders: ShoppingBag,
  "RFID sessions": ScanLine,
  Discrepancies: TriangleAlert,
  "Search queue": ListChecks,
  Reports: ChartNoAxesCombined,
  Assistant: Sparkles,
  Access: ShieldCheck,
};
const descriptions: Record<View, string> = {
  Overview: "Weekly stock counts and reconciliation activity.",
  Products: "Recorded stock, reservations and physical counts by SKU.",
  Orders:
    "All orders for this store. Status reflects the end of the simulation.",
  "RFID sessions": "Inspect full counts and follow-up searches.",
  Discrepancies: "Positive gaps are shortages. Negative gaps are surpluses.",
  "Search queue": "Physical searches ranked by urgency, then variance value.",
  Reports: "Weekly results and downloadable worklists.",
  Assistant: "Read-only answers backed by store records.",
  Access: "Stores available to this local workspace.",
};
export default function Home() {
  const [view, setView] = useState<View>("Overview"),
    [store, setStore] = useState(""),
    [date, setDate] = useState(""),
    [menu, setMenu] = useState(false),
    [compact, setCompact] = useState(false),
    [sku, open] = useState("");
  const stores = useData<Store[]>("stores");
  const id = store || String(stores.data?.[0]?.store_id || "");
  const base = "stores/" + id + "/";
  const sessions = useData<Page>(
    id ? base + "sessions?kind=full&limit=100" : null,
  );
  const weeks = sessions.data?.records.map((r) => String(r.week_of)) || [];
  const week = date || weeks[0] || "";
  function go(v: View) {
    setView(v);
    setMenu(false);
    open("");
    window.scrollTo(0, 0);
  }
  function changeStore(v: string) {
    setStore(v);
    setDate("");
    open("");
  }
  const ctx: Context = { base, week, open, go };
  useEffect(() => {
    function escape(e: KeyboardEvent) {
      if (e.key === "Escape") setMenu(false);
    }
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, []);
  const button = (v: View) => {
    const Icon = nav[v];
    return (
      <button
        key={v}
        title={v}
        aria-label={v}
        aria-current={view === v ? "page" : undefined}
        onClick={() => go(v)}
      >
        <Icon />
        <span>{v}</span>
      </button>
    );
  };
  const dated = !["Access", "Orders"].includes(view);
  return (
    <div
      className={"shell " + (menu ? "menu " : "") + (compact ? "compact" : "")}
    >
      {menu && (
        <button
          className="scrim"
          aria-label="Close menu"
          onClick={() => setMenu(false)}
        />
      )}
      <aside>
        <div className="brand">
          <img src="/icon.svg" width="34" height="34" alt="" />
          <strong>
            Inventory<span>IQ</span>
          </strong>
          <button
            className="mobile plain"
            aria-label="Close navigation"
            onClick={() => setMenu(false)}
          >
            <X />
          </button>
        </div>
        <nav aria-label="Main navigation">
          <small>Workspace</small>
          {(["Overview", "Products", "Orders", "RFID sessions"] as View[]).map(
            button,
          )}
          <small>Operations</small>
          {(
            ["Discrepancies", "Search queue", "Reports", "Assistant"] as View[]
          ).map(button)}
        </nav>
        <div className="bottom">
          <div className="demo">
            <Database size={16} />
            <span>Synthetic data</span>
          </div>
          <button
            className="profile"
            aria-label="Access"
            onClick={() => go("Access")}
          >
            <b>DO</b>
            <div>
              <strong>Demo operator</strong>
              <small>Read-only access</small>
            </div>
            <ChevronRight size={15} />
          </button>
        </div>
      </aside>
      <main>
        <header>
          <div className="flex">
            <button
              className="mobile plain"
              aria-label="Open navigation"
              onClick={() => setMenu(true)}
            >
              <Menu />
            </button>
            <button
              className="desktop plain"
              onClick={() => setCompact(!compact)}
              aria-label="Toggle sidebar"
            >
              <PanelLeft size={19} />
            </button>
            <span className="divider" />
            <span className="crumb">Workspace</span>
            <ChevronRight className="crumb" size={15} />
            <b>{view}</b>
          </div>
          <button className="assist" onClick={() => go("Assistant")}>
            <Sparkles size={16} />
            Ask assistant
          </button>
        </header>
        <div className="body">
          <div className="row title">
            <div>
              <h1>{view === "Overview" ? "Inventory overview" : view}</h1>
              <p className="sub">{descriptions[view]}</p>
            </div>
            {view !== "Access" && (
              <div className="flex selectors">
                <Select
                  icon={<Shop size={16} />}
                  label="Store"
                  value={id}
                  change={changeStore}
                >
                  {stores.data?.map((s) => (
                    <option key={s.store_id} value={s.store_id}>
                      {s.name}
                    </option>
                  ))}
                </Select>
                {dated && (
                  <Select
                    label="Week of"
                    value={week}
                    change={(v) => {
                      setDate(v);
                      open("");
                    }}
                    icon={<CalendarDays size={16} />}
                  >
                    {weeks.map((w) => (
                      <option value={w} key={w}>
                        {day(w)}
                      </option>
                    ))}
                  </Select>
                )}
              </div>
            )}
          </div>
          {!stores.data || !id || !week ? (
            <State
              error={stores.error || sessions.error}
              empty={
                stores.data && !id
                  ? "No authorized stores."
                  : sessions.data
                    ? "No completed weeks."
                    : undefined
              }
            />
          ) : (
            <div key={view + id + week} className="stack">
              {view === "Overview" ? (
                <Overview ctx={ctx} />
              ) : view === "Assistant" ? (
                <Assistant ctx={ctx} />
              ) : view === "RFID sessions" ? (
                <Sessions ctx={ctx} />
              ) : view === "Reports" ? (
                <Reports ctx={ctx} />
              ) : view === "Access" ? (
                <section className="card">
                  <h2 className="pad flex">
                    <ShieldCheck />
                    Store permissions
                  </h2>
                  <Grid
                    headers={["Store", "Role", "Inventory", "Imports", ""]}
                    rows={stores.data.map((s) => [
                      s.name,
                      "Demo operator",
                      "Read only",
                      "Disabled",
                      <button
                        className="link"
                        onClick={() => {
                          changeStore(String(s.store_id));
                          go("Overview");
                        }}
                      >
                        Open <ArrowUpRight size={14} />
                      </button>,
                    ])}
                  />
                </section>
              ) : view === "Search queue" ? (
                <section className="card">
                  <div className="row pad">
                    <h2>Priority list</h2>
                    <DownloadLinks ctx={ctx} />
                  </div>
                  <Queue ctx={ctx} />
                </section>
              ) : (
                <Records ctx={ctx} view={view} />
              )}
            </div>
          )}
          {sku && <ProductDialog ctx={ctx} sku={sku} close={() => open("")} />}
        </div>
      </main>
    </div>
  );
}
