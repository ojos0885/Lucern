"""Compare two exported OpenAPI documents for breaking browser or administrator changes."""

import argparse
import json
from pathlib import Path

METHODS = {"get", "head", "post", "put", "patch", "delete", "options", "trace"}


def resolve(doc, schema):
    seen = set()
    while isinstance(schema, dict) and "$ref" in schema:
        address = schema["$ref"]
        if address in seen or not address.startswith("#/"):
            break
        seen.add(address)
        current = doc
        for part in address[2:].split("/"):
            current = current.get(part.replace("~1", "/").replace("~0", "~"), {})
        schema = current
    return schema if isinstance(schema, dict) else {}


def types(doc, schema):
    schema = resolve(doc, schema)
    if "anyOf" in schema or "oneOf" in schema:
        groups = [types(doc, v) for v in schema.get("anyOf", schema.get("oneOf", []))]
        return set.union(*groups) if groups and all(groups) else set()
    kind = schema.get("type")
    return set(kind) if isinstance(kind, list) else {kind} if kind else set()


def _documented_media_corrections(old, new):
    # The first typed export replaces FastAPI's default untyped JSON declarations
    # on endpoints that already returned files, streams, redirects, or no body.
    if (
        "x-lucern-contract-version" in old.get("info", {})
        or new.get("info", {}).get("x-lucern-contract-version") != 2
    ):
        return {}
    path = Path(__file__).with_name("openapi_media_migration.json")
    return json.loads(path.read_text(encoding="utf-8"))


def _matches_original_media(label, old_operation, new_operation, migrations):
    rule = migrations.get(label)
    if (
        not rule
        or old_operation.get("operationId") != rule["operation_id"]
        or new_operation.get("operationId") != rule["operation_id"]
    ):
        return False
    before = old_operation.get("responses", {}).get("200", {})
    if before.get("content") != {"application/json": {"schema": {}}}:
        return False
    new_success = {key for key in new_operation.get("responses", {}) if key.startswith(("2", "3"))}
    if new_success != {rule["status"]}:
        return False
    after = new_operation["responses"][rule["status"]].get("content", {})
    if sorted(after) != rule["media"]:
        return False
    return all(
        row.get("schema")
        == (
            {"type": "string"}
            if media.startswith("text/")
            else {"type": "string", "format": "binary"}
        )
        for media, row in after.items()
    )


def breaking(old, new):
    problems = set()
    migrations = _documented_media_corrections(old, new)

    def compare(a, b, where, direction, seen, issues):
        pair = (id(a), id(b), direction)
        if pair in seen:
            return
        seen = seen | {pair}
        a, b = resolve(old, a), resolve(new, b)
        # Historical untyped schemas contain no guarantees to compare.
        if not a:
            return
        variants_a = a.get("anyOf") or a.get("oneOf") or []
        variants_b = b.get("anyOf") or b.get("oneOf") or []
        if variants_a or variants_b:
            sources = (variants_b or [b]) if direction == "out" else (variants_a or [a])
            targets = (variants_a or [a]) if direction == "out" else (variants_b or [b])
            for source in sources:
                alternatives = []
                for target in targets:
                    mismatches = set()
                    left, right = (target, source) if direction == "out" else (source, target)
                    compare(left, right, where, direction, seen, mismatches)
                    if not mismatches:
                        break
                    alternatives.append(mismatches)
                else:
                    issues.update(min(alternatives, key=lambda group: (len(group), sorted(group))))
            return
        av, bv = types(old, a), types(new, b)
        a_allowed = av | ({"integer"} if "number" in av else set())
        b_allowed = bv | ({"integer"} if "number" in bv else set())
        if av and (
            (direction == "out" and (not bv or not bv <= a_allowed))
            or (direction == "in" and bv and not av <= b_allowed)
        ):
            issues.add(f"{where} changed allowed types ({direction})")
        ae = set(map(json.dumps, a.get("enum", [a["const"]] if "const" in a else [])))
        be = set(map(json.dumps, b.get("enum", [b["const"]] if "const" in b else [])))
        if (direction == "in" and be and (not ae or not ae <= be)) or (
            direction == "out" and ae and (not be or not be <= ae)
        ):
            issues.add(f"{where} changed allowed enum values ({direction})")
        ar = set(a.get("required", []))
        br = set(b.get("required", []))
        bad = (ar - br) if direction == "out" else (br - ar)
        for key in bad:
            issues.add(f"{where}.{key} changed requiredness ({direction})")
        ap, bp = a.get("properties", {}), b.get("properties", {})
        for key in ap:
            if key in bp:
                compare(ap[key], bp[key], f"{where}.{key}", direction, seen, issues)
            elif direction == "out" or b.get("additionalProperties") is False:
                issues.add(f"{where}.{key} is no longer declared ({direction})")
        if "items" in a and "items" in b:
            compare(a["items"], b["items"], where + "[]", direction, seen, issues)
        for minimum, maximum in (
            ("minimum", "maximum"),
            ("minLength", "maxLength"),
            ("minItems", "maxItems"),
        ):
            for attr, tightens in ((minimum, lambda x, y: x > y), (maximum, lambda x, y: x < y)):
                baseline = a if direction == "in" else b
                changed = b if direction == "in" else a
                if attr in changed and (
                    attr not in baseline or tightens(changed[attr], baseline[attr])
                ):
                    issues.add(f"{where} changed {attr} ({direction})")
        if (
            a.get("additionalProperties")
            and isinstance(a["additionalProperties"], dict)
            and isinstance(b.get("additionalProperties"), dict)
        ):
            compare(
                a["additionalProperties"],
                b["additionalProperties"],
                where + "[*]",
                direction,
                seen,
                issues,
            )

    for path, entry in old.get("paths", {}).items():
        for method, op in entry.items():
            if method not in METHODS or op.get("x-contract-surface") == "internal":
                continue
            label = f"{method.upper()} {path}"
            after = new.get("paths", {}).get(path, {}).get(method)
            if after is None:
                problems.add(label + " was removed")
                continue
            if (
                op.get("x-contract-surface") in {"browser", "admin"}
                and after.get("x-contract-surface") == "internal"
            ):
                problems.add(label + " moved off the published contract")

            def parameters(doc, item, operation):
                values = [
                    resolve(doc, v)
                    for v in [*item.get("parameters", []), *operation.get("parameters", [])]
                ]
                return {(v["in"], v["name"]): v for v in values if "in" in v and "name" in v}

            old_params = parameters(old, entry, op)
            new_params = parameters(new, new["paths"][path], after)
            for key, v in new_params.items():
                previous = old_params.get(key, {})
                if v.get("required") and not previous.get("required"):
                    problems.add(f"{label} now requires {key[0]} {key[1]}")
                if previous:
                    compare(
                        previous.get("schema", {}),
                        v.get("schema", {}),
                        f"{label} {key}",
                        "in",
                        set(),
                        problems,
                    )
            for key in old_params.keys() - new_params.keys():
                problems.add(f"{label} removed {key[0]} {key[1]}")
            before_body = resolve(old, op.get("requestBody", {}))
            after_body = resolve(new, after.get("requestBody", {}))
            if after_body.get("required") and not before_body.get("required"):
                problems.add(label + " now requires a request body")

            def media(a, b, side, where):
                for content, row in a.get("content", {}).items():
                    if content not in b.get("content", {}):
                        problems.add(where + " removed " + content)
                    else:
                        compare(
                            row.get("schema", {}),
                            b["content"][content].get("schema", {}),
                            where + " " + content,
                            side,
                            set(),
                            problems,
                        )

            media(before_body, after_body, "in", label + " request")
            for status, response in op.get("responses", {}).items():
                if not str(status).startswith("2"):
                    continue
                if status == "200" and _matches_original_media(label, op, after, migrations):
                    continue
                if status not in after.get("responses", {}):
                    problems.add(f"{label} removed {status} response")
                else:
                    media(
                        resolve(old, response),
                        resolve(new, after["responses"][status]),
                        "out",
                        f"{label} {status}",
                    )
    return sorted(problems)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    args = parser.parse_args()
    errors = breaking(*(json.loads(p.read_text(encoding="utf-8")) for p in (args.old, args.new)))
    for error in errors:
        print(error)
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
