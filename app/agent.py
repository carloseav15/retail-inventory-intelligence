"""Bilingual read-only assistant. A planner chooses a lookup; SQL supplies every number."""

import json
import re
import unicodedata
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .agent_tools import AssistantTools
from .llm import ChatModel
from .tools import ToolError

SYSTEM_PROMPT = """You select a single read-only tool for a fictional store. Never answer from memory.
Interpret English or Spanish. Use only explicit filters. Omit dates unless given as YYYY-MM-DD.
Use check_inventory for one SKU at a specific or latest week, including RFID counts.
Use sku_history for one SKU over time, weekly_summary for totals, search_queue for priorities,
rfid_sessions for imported RFID sessions or scanner read totals and list_discrepancies for lists and consecutive weeks.
For unsupported questions or requests to change data, do not call tools.
Never invent identifiers or use a store argument. Do not return multiple tool calls."""


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=3, max_length=500)
    selected_week: date | None = None
    language: Literal["en", "es"] | None = None


class AgentAnswer(BaseModel):
    outcome: Literal["answered", "no_data", "no_lookup", "unverified"]
    answer: str
    store_id: int
    planner: str
    sources: list[dict] = Field(default_factory=list)
    sessions: list[dict] = Field(default_factory=list)
    tool_calls: list[dict] = Field(default_factory=list)
    truncated: bool = False


def normalize(text):
    text = text.translate(str.maketrans("‐‑‒–", "----"))
    return "".join(
        c
        for c in unicodedata.normalize("NFD", text.lower())
        if not unicodedata.combining(c)
    )


def local_plan(q, sku, order, week):
    cut = {"week_of": week} if week else {}
    if order or re.search(r"\b(orders?|pedidos?)\b", q):
        args = {"order_id": order} if order else {}
        if sku:
            args["sku"] = sku
        for status, pattern in [
            ("delayed", "delay|retras|demora"),
            ("processing", "processing|proces"),
            ("delivered", "delivered|entregad"),
            ("cancelled", "cancel"),
            ("shipped", "shipped|enviad"),
        ]:
            if re.search(pattern, q):
                args["status"] = status
                break
        return "search_orders", args
    if sku:
        if re.search(r"histor|over time|evolu|tendencia|trend", q):
            return "sku_history", {"sku": sku}
        return "check_inventory", dict(cut, sku=sku)
    if re.search("sesion|session|lecturas|reads|rfid", q):
        return "rfid_sessions", cut
    if re.search("priori|buscar|busqueda|search queue|look for|search for", q):
        return "search_queue", cut
    if re.search(r"which|list|cuales|que productos|consecutiv|repetid|chronic", q):
        args = cut.copy()
        if re.search("short|missing|faltan", q):
            args["direction"] = "short"
        elif re.search("surplus|overage|sobran", q):
            args["direction"] = "over"
        if re.search("never seen|never detected|nunca detect|registro", q):
            args["action"] = "review_record"
        if re.search("resolved|resuelt", q):
            args["transition"] = "resolved"
        elif re.search("repeat|repetid", q):
            args["transition"] = "repeated"
        if set(args) - {"week_of"} or re.search("discrep|diferenc", q):
            return "list_discrepancies", args
    if re.search(
        "summary|resumen|scorecard|shortage|missing|faltan|sobran|recovered|recuper|discrep|inventory|inventario",
        q,
    ):
        return "weekly_summary", cut
    return None


def plan_from_model(model, question, tools):
    message = model.chat(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ],
        tools.definitions(),
    )
    calls = message.get("tool_calls") or []
    if not calls:
        return None
    if not isinstance(calls, list) or len(calls) != 1:
        raise ToolError("Expected one lookup")
    try:
        call = calls[0]["function"]
        args = json.loads(call["arguments"])
        if not isinstance(args, dict) or not isinstance(call["name"], str):
            raise ToolError("Malformed call")
        return call["name"], {k: v for k, v in args.items() if v is not None}
    except (ValueError, KeyError, TypeError) as exc:
        raise ToolError("Malformed call") from exc


def render(name, records, es):
    r = records[0]
    if name == "search_orders":
        labels = {
            "processing": "en proceso",
            "shipped": "enviado",
            "delivered": "entregado",
            "delayed": "retrasado",
            "cancelled": "cancelado",
        }
        return " · ".join(
            f"{x['order_id']} ({x['ordered_on']}): {labels[x['status']] if es else x['status']}"
            for x in records[:5]
        )
    if name == "weekly_summary":
        return (
            f"Faltantes: {r['short_units']}. Sobrantes: {r['over_units']}. Unidades recuperadas: {r['recovered_units']}. Casos resueltos: {r['resolved_lines']}."
            if es
            else f"Short: {r['short_units']}. Surplus: {r['over_units']}. Units recovered: {r['recovered_units']}. Resolved lines: {r['resolved_lines']}."
        )
    if name == "rfid_sessions":
        return " · ".join(
            f"{x['session_id'] or x['kind']}: {x['unique_tags']} "
            + ("etiquetas" if es else "tags")
            + (
                f", {x['total_reads']} " + ("lecturas" if es else "reads")
                if x["total_reads"] is not None
                else (", lecturas sin registrar" if es else ", read total unavailable")
            )
            for x in records
        )
    if name == "check_inventory":
        text = []
        for x in records[:5]:
            s = f"{x['sku']}: "
            s += (
                f"{x['on_hand']} registradas, {x['reserved']} reservadas, {x['available']} disponibles."
                if es
                else f"{x['on_hand']} on hand, {x['reserved']} reserved, {x['available']} available."
            )
            if x["verified_units"] is None:
                s += " Sin conteo completo." if es else " No completed count."
            else:
                recovered = max(0, x["on_hand"] - x["initial_units"]) - max(
                    0, x["pending"]
                )
                s += (
                    f" Iniciales: {x['initial_units']}. Verificadas: {x['verified_units']}. Recuperadas: {recovered}."
                    if es
                    else f" Initial: {x['initial_units']}. Verified: {x['verified_units']}. Recovered: {recovered}."
                )
                s += " " + gap(x, es)
            text.append(s)
        return " ".join(text)
    lines = []
    for x in records[:5]:
        label = x["sku"]
        if name == "sku_history":
            label += f" ({x['week_of']})"
        line = label + ": " + gap(x, es)
        weeks = x["consecutive_weeks"]
        if weeks:
            unit = ("semana" if es else "week") + ("s" if weeks != 1 else "")
            line += f" {weeks} {unit}."
        if x["priority"]:
            line += f" P{x['priority']}."
        lines.append(line)
    return " ".join(lines)


def gap(x, es):
    if not x["pending"]:
        return "Sin diferencia." if es else "Balanced."
    if x["pending"] < 0:
        return ("Sobrantes: " if es else "Surplus: ") + str(-x["pending"]) + "."
    return ("Pendientes: " if es else "Pending: ") + str(x["pending"]) + "."


class Agent:
    def __init__(self, model: ChatModel | None, tools: AssistantTools):
        self.model = model
        self.tools = tools

    def ask(self, body: Question):
        q = normalize(body.question)
        es = (
            body.language == "es"
            if body.language
            else bool(
                re.search(
                    r"[¿¡]|\b(que|cuant\w*|cuales|tienda|resumen|sesiones|faltan\w*|inventario|pedidos?|historial|muest\w*|buscar|lecturas|unidades|dame|hay)\b",
                    q,
                )
            )
        )
        store = self.tools.store_id
        context = {"store_id": store, "planner": "model" if self.model else "local"}

        def reply(outcome, text, **kwargs):
            return AgentAnswer(
                **context,
                outcome=outcome,
                answer=("Tienda " if es else "Store ") + str(store) + ". " + text,
                **kwargs,
            )

        unsupported = (
            "Puedo consultar una tienda y un corte o el historial de un SKU. Usa fechas AAAA-MM-DD."
            if es
            else "Ask about one store and weekly cut, or one SKU history. Use YYYY-MM-DD dates."
        )
        if any(
            int(s) != store for s in re.findall(r"\b(?:store|tienda)\s*#?\s*(\d+)", q)
        ) or re.search(
            r"\b(delete|update|insert|cancel|modify|borra\w*|elimina\w*|cancelar|actualiza\w*|modifica\w*|importar)\b",
            q,
        ):
            return reply("no_lookup", unsupported)
        ids = set(re.findall(r"\b[a-z]{2,8}-\d+(?:-\d+)?\b", q))
        dates = set(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", q))
        if (
            len(ids) > 1
            or len(dates) > 1
            or re.search(r"\b(month|mes|yesterday|ayer|today|hoy)\b", q)
        ):
            return reply("no_lookup", unsupported)
        code = next(iter(ids), "").upper()
        sku, order = ("", code) if code.startswith("SO-") else (code, "")
        week = next(iter(dates), None)
        try:
            # Recovery for a specific SKU is never a store-wide summary.
            if (
                sku
                and re.search(r"recuper|recover", q)
                and not re.search("histor|trend", q)
            ):
                context["planner"] = "local"
                plan = (
                    "check_inventory",
                    {"sku": sku, "week_of": week} if week else {"sku": sku},
                )
            elif self.model:
                plan = plan_from_model(self.model, body.question, self.tools)
            else:
                plan = local_plan(q, sku, order, week)
            if (
                not plan
                and self.model
                and re.search(r"\b(rfid|sesiones|sessions)\b", q)
                and not sku
                and not order
            ):
                context["planner"] = "local_fallback"
                plan = local_plan(q, sku, order, week)
            if not plan:
                return reply("no_lookup", unsupported)
            name, args = plan
            if name == "check_inventory" and not sku and not args.get("product_name"):
                return reply("unverified", unsupported)
            for key, expected in (("sku", sku), ("order_id", order), ("week_of", week)):
                if key in args and normalize(str(args[key])).upper() != expected:
                    raise ToolError("Unverified identifier or date")
                if expected:
                    args[key] = expected
            # Apply the UI default only after verifying planner-supplied dates.
            if body.selected_week and not week and name != "search_orders":
                week = body.selected_week.isoformat()
                args["week_of"] = week
            streak = re.search(
                r"\b(\d+|three|tres|two|dos)\s+(?:consecutive )?(?:weeks|semanas)", q
            )
            if streak:
                if name != "list_discrepancies":
                    raise ToolError("Unsupported time range")
                value = streak[1]
                args["min_weeks"] = {"three": 3, "tres": 3, "two": 2, "dos": 2}.get(
                    value, value
                )
            result = self.tools.lookup(name, json.dumps(args))
        except (ToolError, ValidationError):
            return reply("unverified", unsupported)
        records = result["records"]
        trace = [{"tool": name, "arguments": args, "matches": result["total_matches"]}]
        if not records:
            return reply(
                "no_data",
                ("Sin datos coincidentes" if es else "No matching data")
                + (" " + code if code else "")
                + (" " + week if week else "")
                + ".",
                tool_calls=trace,
            )
        sessions = self.tools.evidence(name, records)
        prefix = ""
        if "week_of" in records[0] and name != "sku_history":
            prefix = records[0]["week_of"] + ". "
        answer = prefix + render(name, records, es)
        if len(records) > 5:
            answer += (
                f" (5 de {result['total_matches']})"
                if es
                else f" (5 of {result['total_matches']})"
            )
        if sessions and name not in ("sku_history", "rfid_sessions"):
            answer += (
                (" Sesiones: " if es else " Sessions: ")
                + ", ".join(x["session_id"] or x["kind"] for x in sessions)
                + "."
            )
        return reply(
            "answered",
            answer,
            sources=records,
            sessions=sessions,
            tool_calls=trace,
            truncated=result["truncated"],
        )
