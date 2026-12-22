import { useState } from "react";
import { Sparkles, ArrowUp, ChevronRight } from "lucide-react";
import { Context, read, day, Row } from "./shared";
type Reply = {
  answer: string;
  planner: string;
  sources: Row[];
  sessions: Row[];
  tool_calls: Row[];
  truncated: boolean;
};
export function Assistant({ ctx }: { ctx: Context }) {
  const [input, edit] = useState(""),
    [busy, wait] = useState(false),
    [error, fail] = useState(""),
    [log, set] = useState<{ question: string; reply: Reply }[]>([]);
  const prompts = [
    "Weekly summary for " + ctx.week,
    "What should I search for on " + ctx.week + "?",
    "Which RFID sessions were recorded on " + ctx.week + "?",
    "Show the count history for CHR-100",
  ];
  async function ask(question: string) {
    if (busy || question.trim().length < 3) return;
    fail("");
    wait(true);
    try {
      const reply = await read<Reply>(ctx.base + "ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, selected_week: ctx.week }),
      });
      set([{ question, reply }, ...log]);
      edit("");
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <section className="card chat">
      <span className="tint">
        <Sparkles />
      </span>
      <h2>Ask about your inventory</h2>
      <p className="sub">
        Ask in English or Spanish. Counts use {ctx.week} unless you specify another
        date. Orders show their final status.
      </p>
      <form
        className="ask"
        onSubmit={(e) => {
          e.preventDefault();
          ask(input);
        }}
      >
        <input
          aria-label="Your question"
          required
          minLength={3}
          maxLength={500}
          value={input}
          onChange={(e) => edit(e.target.value)}
          placeholder="Which items should I look for first?"
          disabled={busy}
        />
        <button
          className="primary"
          aria-label="Send question"
          disabled={busy || input.trim().length < 3}
        >
          <ArrowUp />
        </button>
      </form>
      <div className="suggestions">
        {prompts.map((p) => (
          <button key={p} disabled={busy} onClick={() => ask(p)}>
            {p}
          </button>
        ))}
      </div>
      <div aria-live="polite">
        {busy && <p>Checking records…</p>}
        {error && <p role="alert">{error}</p>}
      </div>
      {log.map(({ question, reply: r }, i) => (
        <article key={log.length - i}>
          <h3>{question}</h3>
          <p>{r.answer}</p>
          <small>
            {r.planner.replace("_", " ")} ·{" "}
            {r.tool_calls
              .map((c) => c.tool + " (" + c.matches + ")")
              .join(", ") || "No lookup"}
          </small>
          {r.sources.length > 0 && (
            <details>
              <summary>
                Source records ({r.sources.length}
                {r.truncated ? " shown" : ""})
              </summary>
              {r.sources.map((s, j) => (
                <div key={j} className="source">
                  {s.sku && (
                    <button
                      className="link"
                      onClick={() => ctx.open(String(s.sku))}
                    >
                      {s.sku}
                      <ChevronRight size={14} />
                    </button>
                  )}
                  <dl>
                    {Object.entries(s)
                      .filter(([, v]) => v != null)
                      .map(([k, v]) => (
                        <div key={k}>
                          <dt>{k.replaceAll("_", " ")}</dt>
                          <dd>
                            {typeof v === "object" ? JSON.stringify(v) : v}
                          </dd>
                        </div>
                      ))}
                  </dl>
                </div>
              ))}
            </details>
          )}
          {r.sessions.length > 0 && (
            <details>
              <summary>Session evidence ({r.sessions.length})</summary>
              {r.sessions.map((s, j) => (
                <p key={j}>
                  {day(String(s.week_of))} · {s.session_id || s.kind} ·{" "}
                  {s.unique_tags} tags
                </p>
              ))}
            </details>
          )}
        </article>
      ))}
    </section>
  );
}
