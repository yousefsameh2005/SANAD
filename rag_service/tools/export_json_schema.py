"""Export every shared contract as JSON Schema (for the Node backend's Ajv and the
frontend's type generator).

    python tools/export_json_schema.py          # regenerate contracts/json_schema
    python tools/export_json_schema.py --check  # exit 1 if the files are out of date

Outputs
  contracts/json_schema/<Model>.json   one schema per contract (self-contained)
  contracts/json_schema/_bundle.json   all contracts under $defs (use this with Ajv)
  contracts/json_schema/_enums.json    every enum with its values
"""

from __future__ import annotations

import argparse
import enum
import json
import sys
from pathlib import Path
from typing import Dict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pydantic import BaseModel  # noqa: E402

import app.shared.schemas as schemas  # noqa: E402
from app.shared.enums import statuses  # noqa: E402

OUT = ROOT / "contracts" / "json_schema"


def models() -> Dict[str, type]:
    found: Dict[str, type] = {}
    for name in sorted(set(schemas.__all__)):
        obj = getattr(schemas, name)
        if isinstance(obj, type) and issubclass(obj, BaseModel) and not getattr(obj, "__pydantic_generic_metadata__", {}).get("parameters"):
            found[obj.__name__] = obj
    return found


def build() -> Dict[str, object]:
    files: Dict[str, object] = {}
    bundle_defs: Dict[str, object] = {}
    for name, model in models().items():
        schema = model.model_json_schema(ref_template="#/$defs/{model}")
        files[f"{name}.json"] = schema
        bundle_defs[name] = {k: v for k, v in schema.items() if k != "$defs"}
        for def_name, def_schema in schema.get("$defs", {}).items():
            bundle_defs.setdefault(def_name, def_schema)
    files["_bundle.json"] = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "SANAD contracts",
        "contract_version": "1.0",
        "$defs": dict(sorted(bundle_defs.items())),
        # Referencing every contract from the root makes type generators
        # (json-schema-to-typescript) emit all of them. Validate against
        # "#/$defs/<Name>", not the root.
        "type": "object",
        "properties": {name: {"$ref": f"#/$defs/{name}"} for name in sorted(bundle_defs)},
    }
    files["_enums.json"] = {
        cls.__name__: [member.value for member in cls]
        for _, cls in sorted(vars(statuses).items())
        if isinstance(cls, type) and issubclass(cls, enum.Enum) and cls.__module__ == statuses.__name__
    }
    return files


def render(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    files = build()
    if args.check:
        stale = [n for n, o in files.items()
                 if not (OUT / n).exists() or (OUT / n).read_text(encoding="utf-8").replace("\r\n", "\n") != render(o)]
        extra = [p.name for p in OUT.glob("*.json") if p.name not in files] if OUT.exists() else []
        if stale or extra:
            print("out of date:", stale, "unexpected:", extra)
            return 1
        print(f"{len(files)} files up to date")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    for name, obj in files.items():
        (OUT / name).write_text(render(obj), encoding="utf-8", newline="\n")
    print(f"wrote {len(files)} files to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
