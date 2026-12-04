"""Pure-stdlib JSON schema and agency policy validator."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


SKILL_ROOT = Path(__file__).resolve().parents[2]
SCHEMAS_DIR = SKILL_ROOT / "schemas"


def _matches_type(value: Any, expected: str) -> bool:
    """Check whether a Python value matches a JSON Schema primitive type."""
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return (isinstance(value, (int, float)) and not isinstance(value, bool))
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "null":
        return value is None
    return True


def validate_against_schema(
    data: Any,
    schema: dict[str, Any],
    path: str = "$",
) -> list[str]:
    """Validate data recursively against a JSON Schema subset and return error strings."""
    errors: list[str] = []

    expected_type = schema.get("type")
    if expected_type is not None:
        allowed_types = expected_type if isinstance(expected_type, list) else [expected_type]
        if not any(_matches_type(data, t) for t in allowed_types):
            errors.append(f"{path}: expected type {allowed_types}, got {type(data).__name__}")
            return errors

    if "enum" in schema and data not in schema["enum"]:
        errors.append(f"{path}: value {data!r} not in allowed enum {schema['enum']}")

    if isinstance(data, str):
        min_len = schema.get("minLength")
        if min_len is not None and len(data) < min_len:
            errors.append(f"{path}: string length {len(data)} < minLength {min_len}")
        pattern = schema.get("pattern")
        if pattern is not None and not re.search(pattern, data):
            errors.append(f"{path}: value {data!r} does not match pattern {pattern!r}")

    if isinstance(data, (int, float)) and not isinstance(data, bool):
        minimum = schema.get("minimum")
        if minimum is not None and data < minimum:
            errors.append(f"{path}: value {data} < minimum {minimum}")
        maximum = schema.get("maximum")
        if maximum is not None and data > maximum:
            errors.append(f"{path}: value {data} > maximum {maximum}")

    if isinstance(data, dict):
        for req_key in schema.get("required", []):
            if req_key not in data:
                errors.append(f"{path}: missing required field '{req_key}'")

        props = schema.get("properties", {})
        add_props = schema.get("additionalProperties", True)
        for key, val in data.items():
            child_path = f"{path}.{key}"
            if key in props:
                errors.extend(validate_against_schema(val, props[key], child_path))
            elif isinstance(add_props, dict):
                errors.extend(validate_against_schema(val, add_props, child_path))
            elif add_props is False:
                errors.append(f"{child_path}: additional property not allowed")

    if isinstance(data, list) and "items" in schema:
        item_schema = schema["items"]
        for idx, item in enumerate(data):
            errors.extend(validate_against_schema(item, item_schema, f"{path}[{idx}]"))

    return errors


def validate_domain_rules(schema_name: str, data: dict[str, Any]) -> list[str]:
    """Enforce agency-specific semantic invariants beyond structural JSON Schema."""
    errors: list[str] = []

    if schema_name == "qa-report.schema.json":
        creator = (data.get("creator_agent") or "").strip().lower()
        reviewer = (data.get("reviewer_agent") or "").strip().lower()
        if creator and reviewer and creator == reviewer:
            errors.append("Policy violation: creator_agent and reviewer_agent must not be identical.")
        findings = data.get("findings") or []
        has_critical = any(
            isinstance(f, dict) and str(f.get("severity", "")).lower() == "critical"
            for f in findings
        )
        if has_critical and (data.get("verdict") == "PASS" or data.get("publication_ready") is True):
            errors.append("Policy violation: Critical QA finding blocks PASS and publication_ready status.")

    if schema_name == "keyword.schema.json":
        if data.get("volume_status") == "unavailable_no_tool" and data.get("measured_volume") is not None:
            errors.append("Policy violation: measured_volume must be null when volume_status is unavailable_no_tool.")

    if schema_name == "feedback.schema.json":
        if not data.get("performance_data_supplied") and data.get("performance_metrics"):
            errors.append("Policy violation: performance_metrics present while performance_data_supplied is false.")

    return errors


def validate_file(schema_name: str, json_path: Path) -> list[str]:
    """Load a schema and JSON document and return all validation errors."""
    schema_path = SCHEMAS_DIR / schema_name
    if not schema_path.exists():
        return [f"Schema not found: {schema_path}"]
    with schema_path.open("r", encoding="utf-8") as sh:
        schema = json.load(sh)
    with json_path.open("r", encoding="utf-8") as jh:
        data = json.load(jh)
    errors = validate_against_schema(data, schema)
    if isinstance(data, dict):
        errors.extend(validate_domain_rules(schema_name, data))
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate JSON artifact against an agency schema.")
    parser.add_argument("--schema", required=True, help="Schema filename, e.g. brand.schema.json")
    parser.add_argument("--file", required=True, help="Path to JSON file to validate")
    args = parser.parse_args(argv)

    errors = validate_file(args.schema, Path(args.file))
    if errors:
        for err in errors:
            print(f"INVALID: {err}", file=sys.stderr)
        return 1
    print(f"VALID: {args.file} conforms to {args.schema}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
