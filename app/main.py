"""Local inventory API. Keep dataset choice and permissions outside request inputs."""

import os
import secrets
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import sql
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, PositiveInt, TypeAdapter, ValidationError

from inventory import ROOT

from . import reconciliation as recon
from . import rfid
from .agent import Agent, AgentAnswer, Question
from .agent_tools import AssistantTools
from .config import Settings
from .limits import LimitReached, UsageLimiter
from .llm import ModelUnavailable, QuotaUsedUp, connect
from .tools import (
    MAX_RECORDS,
    Catalog,
    CheckInventory,
    Readings,
    SearchOrders,
    Sessions,
    Toolbox,
)

bearer = HTTPBearer(auto_error=False)


def load_access(variable="RII_KEYS"):
    try:
        keys = TypeAdapter(dict[str, set[PositiveInt]]).validate_json(
            os.environ.get(variable, ""), strict=True
        )
    except ValidationError:
        raise RuntimeError(
            f"Configure {variable} as a JSON mapping of tokens to store IDs"
        ) from None
    if not keys or any(
        len(k) < 32 or not k.isascii() or not k.isalnum() or not v
        for k, v in keys.items()
    ):
        raise RuntimeError(
            "Use alphanumeric tokens of at least 32 characters and nonempty store lists"
        )
    return keys


@asynccontextmanager
async def lifespan(app):
    app.state.keys = load_access()
    settings = Settings()
    app.state.model = None
    app.state.limiter = UsageLimiter(
        settings.questions_per_visitor_hour, settings.questions_per_day
    )
    if settings.rii_agent_mode == "model":
        if settings.missing_credentials:
            raise RuntimeError(
                "Missing assistant credentials: "
                + ", ".join(settings.missing_credentials)
            )
        app.state.model = connect(settings)
    app.state.import_keys = (
        load_access("RII_IMPORT_KEYS") if "RII_IMPORT_KEYS" in os.environ else {}
    )
    if app.state.keys.keys() & app.state.import_keys.keys():
        raise RuntimeError("Use different read and import tokens")
    dataset = os.environ.get("RII_DATASET", "sample")
    if not dataset.isascii() or not dataset.isidentifier() or len(dataset) > 40:
        raise RuntimeError("Invalid RII_DATASET")
    if os.environ.get("RII_POSTGRES") == "external":
        if not all(
            os.environ.get(key)
            for key in ("PGHOST", "PGDATABASE", "PGUSER", "PGPASSWORD")
        ):
            raise RuntimeError(
                "External PostgreSQL requires explicit connection settings"
            )
        app.state.uri = ""  # libpq reads PG* without logging a connection string
    else:
        import pgserver

        path = ROOT / ".local/db"
        if not (path / "PG_VERSION").is_file():
            raise RuntimeError("Run inventory.py first")
        server = pgserver.get_server(path)
        app.state.uri = server.get_uri()
    app.state.schema = "demo_" + dataset
    with psycopg.connect(app.state.uri) as conn:
        if not conn.execute(
            "SELECT 1 FROM pg_matviews WHERE schemaname=%s AND matviewname='weekly_evidence'",
            (app.state.schema,),
        ).fetchone():
            raise RuntimeError(
                "Run inventory.py with the selected dataset parameters to install weekly evidence"
            )
        app.state.import_ready = bool(
            conn.execute(
                "SELECT 1 FROM pg_tables WHERE schemaname=%s AND tablename='rfid_imports'",
                (app.state.schema,),
            ).fetchone()
        )
    yield


def authorized_stores(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
):
    if credentials and credentials.credentials.isascii():
        for token, stores in request.app.state.keys.items():
            if secrets.compare_digest(token, credentials.credentials):
                return stores
    raise HTTPException(
        401, "Valid access token required", headers={"WWW-Authenticate": "Bearer"}
    )


def connection(request: Request):
    state = request.app.state
    with psycopg.connect(state.uri, row_factory=dict_row, connect_timeout=3) as conn:
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        conn.read_only = True
        conn.execute(
            sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(state.schema))
        )
        conn.execute("SET LOCAL statement_timeout='5s'")
        yield conn


Access = Annotated[set[int], Depends(authorized_stores)]
DB = Annotated[psycopg.Connection, Depends(connection)]


def get_toolbox(store_id: int, allowed: Access, db: DB):
    if store_id not in allowed:
        raise HTTPException(403, "Store access denied")
    if not db.execute("SELECT 1 FROM stores WHERE store_id=%s", (store_id,)).fetchone():
        raise HTTPException(404, "Unknown store")
    return Toolbox(db, store_id)


app = FastAPI(
    title="Retail Inventory Intelligence",
    description="Synthetic retail data. Session uploads require a separate import token.",
    lifespan=lifespan,
)
router = APIRouter(prefix="/stores/{store_id}")
Tools = Annotated[Toolbox, Depends(get_toolbox)]


@app.exception_handler(psycopg.OperationalError)
async def database_unavailable(request: Request, exc: psycopg.OperationalError):
    return JSONResponse(
        status_code=503, content={"detail": "Database unavailable or query timed out"}
    )


@app.get("/health")
def health(db: DB):
    db.execute("SELECT 1 FROM scenario").fetchone()
    return {"database_ready": True}


@app.get("/stores")
def stores(allowed: Access, db: DB):
    return db.execute(
        "SELECT * FROM stores WHERE store_id=ANY(%s) ORDER BY store_id",
        (list(allowed),),
    ).fetchall()


class Pagination(BaseModel):
    limit: int = Field(MAX_RECORDS, ge=1, le=100)
    offset: int = Field(0, ge=0, le=5_000_000)


class InventoryPage(CheckInventory, Pagination):
    pass


class CatalogPage(Catalog, Pagination):
    pass


class OrderPage(SearchOrders, Pagination):
    pass


class SessionPage(Sessions, Pagination):
    pass


class ReadingPage(Readings, Pagination):
    pass


def page(tools, params, filters):
    args = filters.model_validate(params.model_dump(exclude={"limit", "offset"}))
    result = tools.page(args, params.limit, params.offset)
    result["next_offset"] = (
        params.offset + params.limit if result["truncated"] else None
    )
    return result


@router.get("/products")
def products(tools: Tools, params: Annotated[CatalogPage, Query()]):
    """Products carried by this store."""
    return page(tools, params, Catalog)


@router.get("/inventory")
def inventory(tools: Tools, params: Annotated[InventoryPage, Query()]):
    """Weekly book stock and physical evidence. Omit week_of for the latest cut."""
    return page(tools, params, CheckInventory)


@router.get("/orders")
def orders(tools: Tools, params: Annotated[OrderPage, Query()]):
    """Orders with all their line items. Status is at the end of the scenario."""
    return page(tools, params, SearchOrders)


@router.get("/sessions")
def sessions(tools: Tools, params: Annotated[SessionPage, Query()]):
    """Full counts and targeted searches, newest first."""
    return page(tools, params, Sessions)


@router.get("/readings")
def readings(tools: Tools, params: Annotated[ReadingPage, Query()]):
    """Individual observations for a specified week. A tag can occur in both sessions."""
    return page(tools, params, Readings)


class ReconciliationPage(recon.Filters, Pagination):
    pass


class QueuePage(recon.Cut, Pagination):
    pass


def report_page(tools, query, params):
    return recon.listing(
        tools,
        query,
        params.model_dump(exclude={"limit", "offset"}),
        params.limit,
        params.offset,
    )


@router.get("/reconciliation")
def reconciliation(tools: Tools, params: Annotated[ReconciliationPage, Query()]):
    """Compare a full count with the preceding week. Defaults to latest completed cut."""
    return report_page(tools, recon.DETAILS, params)


@router.get("/reconciliation/history/{sku}")
def history(tools: Tools, sku: str, params: Annotated[Pagination, Query()]):
    """Trace one SKU across all completed cuts, most recent first."""
    return recon.listing(
        tools, recon.HISTORY, {"sku": sku, "week_of": None}, params.limit, params.offset
    )


@router.get("/scorecard")
def scorecard(tools: Tools, params: Annotated[recon.Cut, Query()]):
    """Weekly gross discrepancies and recovery evidence, never a net loss estimate."""
    reports = recon.rows(tools, recon.SUMMARY, week_of=params.week_of)
    if not reports:
        raise HTTPException(404, "No completed count for this week")
    return reports[0]


@router.get("/search-queue")
def search_queue(tools: Tools, params: Annotated[QueuePage, Query()]):
    """Prioritized physical searches only, excluding record reviews and surpluses."""
    return report_page(tools, recon.QUEUE, params)


@router.get("/search-queue.csv", response_class=Response)
def export_search_queue(tools: Tools, params: Annotated[recon.Export, Query()]):
    """Download the entire worklist in English or Spanish."""
    return recon.worklist(tools, params)


@router.get("/imports")
def imports(tools: Tools, params: Annotated[SessionPage, Query()], request: Request):
    """Trace an uploaded session to its observations via store, week and kind."""
    if not request.app.state.import_ready:
        raise HTTPException(503, "Run the dataset generator to install RFID tables")
    return recon.listing(
        tools,
        """
        SELECT * FROM rfid_imports WHERE store_id=%(store)s
        AND (%(week_of)s::date IS NULL OR week_of=%(week_of)s)
        AND (%(kind)s::text IS NULL OR kind=%(kind)s)
        ORDER BY week_of DESC,kind
    """,
        {"week_of": params.week_of, "kind": params.kind},
        params.limit,
        params.offset,
    )


def import_file(state, store_id, data, preview):
    with psycopg.connect(state.uri, connect_timeout=3) as conn:
        conn.execute(
            sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(state.schema))
        )
        conn.execute("SET LOCAL lock_timeout='5s'")
        conn.execute("SET LOCAL statement_timeout='120s'")
        return rfid.import_session(conn, data, store_id, preview=preview)


@router.post(
    "/imports",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"text/csv": {"schema": {"type": "string"}}},
        }
    },
)
async def upload(
    store_id: int,
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    preview: bool = False,
):
    """Validate a synthetic CSV or commit it with a fresh weekly reconciliation."""
    state = request.app.state
    if not credentials:
        raise HTTPException(
            401, "Import token required", headers={"WWW-Authenticate": "Bearer"}
        )
    token = credentials.credentials
    if not token.isascii() or not any(
        secrets.compare_digest(token, k) and store_id in stores
        for k, stores in state.import_keys.items()
    ):
        raise HTTPException(403, "Import not allowed for this store")
    if not state.import_ready:
        raise HTTPException(503, "Run the dataset generator to install RFID tables")
    if (
        request.headers.get("content-type", "").split(";")[0].strip().lower()
        != "text/csv"
    ):
        raise HTTPException(415, "Send a text/csv body")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > rfid.MAX_BYTES:
            raise HTTPException(413, "File exceeds 8 MiB")
        data.extend(chunk)
    try:
        return await run_in_threadpool(
            import_file, state, store_id, bytes(data), preview
        )
    except rfid.Conflict as error:
        raise HTTPException(409, str(error)) from error
    except rfid.InvalidBatch as error:
        raise HTTPException(422, str(error)) from error


@router.post("/ask")
def ask(body: Question, tools: Tools, request: Request) -> AgentAnswer:
    """Answer a store-scoped question with database records and session evidence."""
    state = request.app.state
    if not state.import_ready:
        raise HTTPException(503, "Run the dataset generator to install RFID tables")
    try:
        if state.model is not None:
            state.limiter.count(request.client.host if request.client else "local")
        return Agent(state.model, AssistantTools(tools.conn, tools.store_id)).ask(body)
    except LimitReached as limit:
        raise HTTPException(
            429, str(limit), headers={"Retry-After": str(limit.retry_after)}
        ) from limit
    except QuotaUsedUp as exc:
        raise HTTPException(503, "Model quota unavailable") from exc
    except ModelUnavailable as exc:
        raise HTTPException(502, "Model unavailable") from exc


@router.get("/trend")
def trend(tools: Tools, week_of: date):
    """Twelve completed weekly cuts up to and including the selected date."""
    return recon.rows(tools, recon.TREND, week=week_of)


app.include_router(router)
