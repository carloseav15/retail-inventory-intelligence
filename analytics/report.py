"""Generate a portable PBIP from the dbt aggregates. No external data source or keys."""

import base64
import json
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE / "powerbi"
REPORT = PROJECT / "Inventory.Report"
MODEL = PROJECT / "Inventory.SemanticModel"
DEFINITION = REPORT / "definition"
BASE = "https://developer.microsoft.com/json-schemas/fabric/"
DEF = "item/report/definition/"
FIELDS = {
    "store_name": "Store",
    "week_of": "Week",
    "products": "Products",
    "short_units": "Short",
    "over_units": "Surplus",
    "pending_usd": "PendingUSD",
    "exposure_usd": "ExposureUSD",
    "initial_short": "InitialShort",
    "recovered_units": "Recovered",
    "open_lines": "OpenLines",
    "repeated_lines": "Repeats",
    "persistent_lines": "Persistent",
    "resolved_lines": "Resolved",
}
METRICS = {
    "Units short": "Short",
    "Surplus units": "Surplus",
    "Pending value": "PendingUSD",
    "Gross exposure": "ExposureUSD",
    "Initially missing": "InitialShort",
    "Recovered units": "Recovered",
    "Open cases": "OpenLines",
    "Repeated cases": "Repeats",
    "Persistent cases": "Persistent",
    "Resolved cases": "Resolved",
}


def save(path, schema=None, **data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if schema:
        data = {"$schema": BASE + schema + "/schema.json", **data}
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def model(rows):
    def encode(k, v):
        if k in ("store_name", "week_of"):
            return str(v)
        return float(v) if k.endswith("_usd") else int(v)

    values = [[encode(k, row[k]) for k in FIELDS] for row in rows]
    preview = [dict(zip(FIELDS.values(), row, strict=True)) for row in values]
    (HERE / "Weekly-review.html").write_text(
        (HERE / "preview.html")
        .read_text()
        .replace("__WEEKLY_ROWS__", json.dumps(preview).replace("<", "\\u003c")),
        encoding="utf-8",
    )
    payload = base64.b64encode(
        json.dumps(values, separators=(",", ":")).encode()
    ).decode()
    columns = []
    for f in FIELDS.values():
        dtype = (
            "string"
            if f in ("Week", "Store")
            else "decimal"
            if f.endswith("USD")
            else "int64"
        )
        columns.append(
            {
                "name": f,
                "sourceColumn": f,
                "dataType": dtype,
                "summarizeBy": "none",
                "isHidden": dtype != "string",
            }
        )
    expr = [
        "let",
        f'    Rows = Json.Document(Binary.FromText("{payload}", BinaryEncoding.Base64)),',
        "    Data = Table.FromRows(Rows, {"
        + ", ".join(f'"{f}"' for f in FIELDS.values())
        + "}),",
        "    Typed = Table.TransformColumnTypes(Data, {"
        + ", ".join(
            '{"'
            + c["name"]
            + '", '
            + {
                "string": "type text",
                "decimal": "Currency.Type",
                "int64": "Int64.Type",
            }[c["dataType"]]
            + "}"
            for c in columns
        )
        + "})",
        "in",
        "    Typed",
    ]
    measures = []
    for label, col in METRICS.items():
        measures.append(
            {
                "name": label,
                "expression": f"VAR Cut = MAX('Weekly'[Week]) RETURN CALCULATE(SUM('Weekly'[{col}]), 'Weekly'[Week] = Cut)",
                "formatString": '"$"#,0.00' if col.endswith("USD") else "#,0",
            }
        )
    for label, num, den in [
        ("Recurrence rate", "Repeated cases", "Open cases"),
        ("Recovery rate", "Recovered units", "Initially missing"),
    ]:
        measures.append(
            {
                "name": label,
                "expression": f"DIVIDE([{num}], [{den}])",
                "formatString": "0.0%",
            }
        )
    measures.append(
        {
            "name": "Period recoveries",
            "expression": "SUM('Weekly'[Recovered])",
            "formatString": "#,0",
        }
    )
    table = {
        "name": "Weekly",
        "columns": columns,
        "measures": measures,
        "partitions": [
            {
                "name": "Weekly",
                "mode": "import",
                "source": {"type": "m", "expression": expr},
            }
        ],
    }
    save(
        MODEL / "model.bim",
        name="Inventory",
        compatibilityLevel=1600,
        model={
            "culture": "en-US",
            "defaultPowerBIDataSourceVersion": "powerBI_V3",
            "tables": [table],
        },
    )


def field(name):
    kind = "Column" if name in ("Week", "Store") else "Measure"
    return {
        "field": {
            kind: {"Expression": {"SourceRef": {"Entity": "Weekly"}}, "Property": name}
        },
        "queryRef": "Weekly." + name,
        "nativeQueryRef": name,
    }


def literal(s):
    return {"expr": {"Literal": {"Value": s}}}


def visual(folder, index, title, kind, box, **roles):
    name = f"{index:020x}"
    x, y, w, h = box
    query = {k: {"projections": [field(v) for v in vals]} for k, vals in roles.items()}
    visual = {
        "visualType": kind,
        "query": {"queryState": query},
        "drillFilterOtherVisuals": True,
        "visualContainerObjects": {
            "title": [
                {
                    "properties": {
                        "show": literal("true"),
                        "text": literal("'" + title + "'"),
                    }
                }
            ],
            "border": [
                {"properties": {"show": literal("true"), "radius": literal("8D")}}
            ],
        },
    }
    if kind in ("lineChart", "clusteredColumnChart"):
        visual["query"]["sortDefinition"] = {
            "sort": [
                {
                    "field": field(roles["Category"][0])["field"],
                    "direction": "Ascending",
                }
            ]
        }
    save(
        folder / "visuals" / name / "visual.json",
        DEF + "visualContainer/2.1.0",
        name=name,
        position={
            "x": x,
            "y": y,
            "width": w,
            "height": h,
            "z": index,
            "tabOrder": index,
        },
        visual=visual,
    )


def report(rows):
    model(rows)
    save(
        PROJECT / "Inventory.pbip",
        "pbip/pbipProperties/1.0.0",
        version="1.0",
        artifacts=[{"report": {"path": "Inventory.Report"}}],
    )
    save(
        MODEL / "definition.pbism",
        "item/semanticModel/definitionProperties/1.0.0",
        version="1.0",
    )
    save(
        REPORT / "definition.pbir",
        "item/report/definitionProperties/2.0.0",
        version="4.0",
        datasetReference={"byPath": {"path": "../Inventory.SemanticModel"}},
    )
    save(DEFINITION / "version.json", DEF + "versionMetadata/1.0.0", version="2.0.0")
    save(
        DEFINITION / "report.json",
        DEF + "report/2.0.0",
        themeCollection={
            "baseTheme": {
                "name": "CY24SU10",
                "reportVersionAtImport": "5.59",
                "type": "SharedResources",
            }
        },
        resourcePackages=[
            {
                "name": "SharedResources",
                "type": "SharedResources",
                "items": [
                    {
                        "name": "CY24SU10",
                        "path": "BaseThemes/CY24SU10.json",
                        "type": "BaseTheme",
                    }
                ],
            }
        ],
    )
    page = "a56fa71722bb4cc78121"
    save(
        DEFINITION / "pages/pages.json",
        DEF + "pagesMetadata/1.0.0",
        pageOrder=[page],
        activePageName=page,
    )
    folder = DEFINITION / "pages" / page
    save(
        folder / "page.json",
        DEF + "page/2.0.0",
        name=page,
        displayName="Inventory IQ · Weekly review",
        width=1280,
        height=810,
        displayOption="FitToPage",
    )
    visual(folder, 1, "Store", "slicer", (20, 12, 610, 104), Values=["Store"])
    visual(
        folder,
        2,
        "Weeks · KPIs use the latest selected cut",
        "slicer",
        (650, 12, 610, 104),
        Values=["Week"],
    )
    for i, label in enumerate(
        ["Pending value", "Gross exposure", "Recurrence rate", "Recovered units"]
    ):
        visual(
            folder, 3 + i, label, "card", (20 + 315 * i, 130, 295, 118), Values=[label]
        )
    visual(
        folder,
        7,
        "Open and repeated cases by week",
        "lineChart",
        (20, 264, 700, 270),
        Category=["Week"],
        Y=["Open cases", "Repeated cases"],
    )
    visual(
        folder,
        8,
        "Recoveries by store · Selected weeks",
        "clusteredColumnChart",
        (740, 264, 520, 270),
        Category=["Store"],
        Y=["Period recoveries"],
    )
    visual(
        folder,
        9,
        "Store detail · Latest selected week",
        "tableEx",
        (20, 550, 1240, 242),
        Values=[
            "Store",
            "Units short",
            "Surplus units",
            "Pending value",
            "Repeated cases",
            "Persistent cases",
            "Resolved cases",
            "Initially missing",
            "Recovered units",
            "Recovery rate",
        ],
    )
    with zipfile.ZipFile(
        HERE / "Inventory-IQ.zip", "w", zipfile.ZIP_DEFLATED
    ) as archive:
        for path in sorted(PROJECT.rglob("*")):
            if (
                path.is_file()
                and path.suffix in (".json", ".pbip", ".pbir", ".pbism", ".bim")
                and ".pbi" not in path.parts
            ):
                archive.write(path, path.relative_to(PROJECT))
