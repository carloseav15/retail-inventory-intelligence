"""Validate report definitions using Microsoft's published PBIR JSON schemas."""

import base64
import json
import re
import zipfile
from functools import lru_cache

import requests
from jsonschema import Draft7Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT7
from report import BASE, HERE, MODEL, PROJECT


@lru_cache
def fetch(uri):
    if not uri.startswith(BASE):
        raise ValueError(uri)
    response = requests.get(uri, timeout=15)
    response.raise_for_status()
    return Resource.from_contents(response.json(), default_specification=DRAFT7)


def check_bundle():
    (table,) = json.loads((MODEL / "model.bim").read_text())["model"]["tables"]
    fields = {
        key: {item["name"] for item in table[group]}
        for key, group in [("Column", "columns"), ("Measure", "measures")]
    }
    expr = " ".join(table["partitions"][0]["source"]["expression"])
    payload = expr.split('Binary.FromText("')[1].split('"')[0]
    rows = json.loads(base64.b64decode(payload, validate=True))
    columns = [c["name"] for c in table["columns"]]
    preview = (HERE / "Weekly-review.html").read_text().split("const data = ")[1]
    data, _ = json.JSONDecoder().raw_decode(preview)
    if not rows or data != [dict(zip(columns, row, strict=True)) for row in rows]:
        raise ValueError("Preview and model disagree")
    for measure in table["measures"]:
        for ref in re.findall(r"\[([^]]+)\]", measure["expression"]):
            if ref not in fields["Column"] | fields["Measure"]:
                raise ValueError(ref)
    for path in PROJECT.rglob("visual.json"):
        roles = json.loads(path.read_text())["visual"]["query"]["queryState"]
        for role in roles.values():
            for proj in role["projections"]:
                for kind, field in proj["field"].items():
                    if (
                        field["Property"] not in fields[kind]
                        or field["Expression"]["SourceRef"]["Entity"] != table["name"]
                    ):
                        raise ValueError(proj)
    with zipfile.ZipFile(HERE / "Inventory-IQ.zip") as archive:
        for path in PROJECT.rglob("*"):
            if (
                path.is_file()
                and ".pbi" not in path.parts
                and path.suffix in (".json", ".pbip", ".pbir", ".pbism", ".bim")
            ) and (
                archive.read(path.relative_to(PROJECT).as_posix()) != path.read_bytes()
            ):
                raise ValueError(path)
    print(len(rows), "rows in both exports, field references and ZIP checked")


def validate():
    check_bundle()
    registry = Registry(retrieve=fetch)
    count = 0
    for path in sorted(PROJECT.rglob("*")):
        if (
            path.is_file()
            and path.suffix in (".json", ".pbip", ".pbir", ".pbism")
            and ".pbi" not in path.parts
        ):
            doc = json.loads(path.read_text())
            schema = fetch(doc["$schema"]).contents
            validator = Draft7Validator(schema, registry=registry)
            validator.validate(doc)
            count += 1
    print(count, "validated Microsoft schemas")


if __name__ == "__main__":
    validate()
