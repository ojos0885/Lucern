"""Pre-dispatch validation of model-authored tool arguments.

Under a large tool surface and a long history, models intermittently emit a
native function call whose ``arguments`` is empty (or partial) even though
the schema marks fields required — reproduced on several OpenAI-compatible
providers (issue #779).

Before this guard those calls were dispatched as-is, so the *tool* was left
to reject them: ``exec`` raised ``ValueError: exec requires a non-empty
command`` and ``write_note`` answered ``Unknown mode ''``. Neither reads as
"you forgot an argument", so the model re-emitted the same malformed call
until the loop budget ran out — one report saw 5 of 7 ``write_note`` calls
in a single turn arrive empty and retried 5–7 times.

The guard converts that into one self-correcting round: the call is never
dispatched, and the ``role=tool`` body names exactly which required
arguments were missing and what shape they take, which is what the next
iteration needs to re-emit a well-formed call.

Deliberately free of dispatcher, registry, and stream concerns: it maps a
:class:`~deeptutor.core.tool_protocol.ToolDefinition` plus the prepared
kwargs to a list of missing arguments and a corrective message, so any call
site that dispatches model-authored tool calls can reuse it and the rules
stay unit-testable on their own.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from deeptutor.core.tool_protocol import ToolDefinition


@dataclass(frozen=True)
class RequiredArg:
    """A required parameter, reduced to what the corrective message needs."""

    name: str
    type: str = ""
    enum: tuple[str, ...] = ()

    def describe(self) -> str:
        parts = [self.type or "value"]
        if self.enum:
            parts.append("one of: " + " | ".join(self.enum))
        return f"{self.name} ({', '.join(parts)})"


def _is_supplied(value: Any) -> bool:
    """Whether a kwarg counts as actually provided.

    A schema-authorized ``None`` is handled separately by the caller. Other
    ``None`` values and blank strings are treated as absent because that is
    how a provider serialises "the model left this out" in practice. Empty
    collections are left alone: ``[]`` / ``{}`` can be a deliberate value
    for an array or object parameter, and rejecting them would refuse calls
    that used to work.
    """
    if value is None:
        return False
    if isinstance(value, str) and not value.strip():
        return False
    return True


def _allows_null(definition: ToolDefinition, name: str) -> bool:
    """Whether an explicitly present null satisfies this property's schema.

    Evaluate only null, not the rest of the tool's validation contract.
    Retaining the root schema resolves local references and honors its
    declared draft. An empty registry prevents network access for remote
    references; invalid, unresolved, or cyclic schemas keep the existing
    rejection.
    """
    parameters = definition.to_openai_schema()["function"]["parameters"]
    properties = parameters.get("properties")
    if not isinstance(properties, dict) or name not in properties:
        return False
    from jsonschema.exceptions import SchemaError
    from jsonschema.validators import validator_for
    from referencing import Registry
    from referencing.exceptions import Unresolvable

    schema = properties[name]
    try:
        validator_type = validator_for(parameters)
        validator_type.check_schema(parameters)
        validator = validator_type(parameters, registry=Registry())
        return validator.evolve(schema=schema).is_valid(None)
    except (SchemaError, Unresolvable, RecursionError):
        return False


def required_args(definition: ToolDefinition) -> list[RequiredArg]:
    """Required parameters of a tool, excluding any that carry a default.

    A parameter with a default is satisfiable without the model naming it,
    so treating it as required would reject calls the tool can serve.

    Handles both schema flavours: ``raw_parameters`` (verbatim JSON Schema,
    used by MCP adapters) and the :class:`ToolParameter` rows built-ins
    declare.
    """
    raw = definition.raw_parameters
    if raw is not None:
        names = raw.get("required")
        if not isinstance(names, list):
            return []
        properties = raw.get("properties")
        properties = properties if isinstance(properties, dict) else {}
        args: list[RequiredArg] = []
        for name in names:
            if not isinstance(name, str) or not name:
                continue
            prop = properties.get(name)
            prop = prop if isinstance(prop, dict) else {}
            if "default" in prop:
                continue
            enum = prop.get("enum")
            args.append(
                RequiredArg(
                    name=name,
                    type=str(prop.get("type") or ""),
                    enum=tuple(str(v) for v in enum) if isinstance(enum, list) else (),
                )
            )
        return args

    return [
        RequiredArg(
            name=p.name,
            type=p.type,
            enum=tuple(str(v) for v in p.enum) if p.enum else (),
        )
        for p in definition.parameters
        if p.required and p.default is None
    ]


def unsatisfied_required_args(
    definition: ToolDefinition,
    args: dict[str, Any],
) -> tuple[list[RequiredArg], list[RequiredArg]]:
    """Split unsatisfied required parameters into absent vs present-but-blank.

    Thinking models sometimes deliberately pass ``""`` (scaffold now, fill
    later). Framing that as "missing" contradicts the model's own view of
    the call and drives verbatim retries (#1101). The rejection still
    blocks dispatch — only the corrective wording differs.
    """
    absent: list[RequiredArg] = []
    blank: list[RequiredArg] = []
    for arg in required_args(definition):
        if arg.name not in args:
            absent.append(arg)
            continue
        value = args[arg.name]
        if value is None:
            if not _allows_null(definition, arg.name):
                absent.append(arg)
        elif isinstance(value, str) and not value.strip():
            blank.append(arg)
        elif not _is_supplied(value):
            absent.append(arg)
    return absent, blank


def missing_required_args(
    definition: ToolDefinition,
    args: dict[str, Any],
) -> list[RequiredArg]:
    """Required parameters the call failed to supply.

    ``args`` must be the *prepared* kwargs — i.e. after server-side
    augmentation — so an argument the pipeline injects on the model's behalf
    counts as supplied.
    """
    absent, blank = unsatisfied_required_args(definition, args)
    return [*absent, *blank]


def missing_args_message(
    tool_name: str,
    missing: list[RequiredArg],
    *,
    empty: list[RequiredArg] | None = None,
) -> str:
    """Corrective ``role=tool`` body for a call that was never dispatched.

    Names the missing / empty arguments and their accepted shape, and says
    plainly that repeating the same call will fail again — the model's
    failure mode here is retrying verbatim, not misreading the schema.

    Pass *absent* keys in ``missing`` and *present-but-blank* keys in
    ``empty`` so thinking models that deliberately sent ``""`` get feedback
    that matches what they did (#1101). Legacy callers that only pass a
    combined ``missing`` list keep the original "without its required
    argument(s)" framing.
    """
    absent = list(missing)
    blank = list(empty or [])

    clauses: list[str] = []
    if absent:
        named = ", ".join(f"`{arg.name}`" for arg in absent)
        shapes = "; ".join(arg.describe() for arg in absent)
        clauses.append(
            f"`{tool_name}` was called without its required argument(s): {named}. "
            f"Expected: {shapes}."
        )
    if blank:
        named = ", ".join(f"`{arg.name}`" for arg in blank)
        shapes = "; ".join(arg.describe() for arg in blank)
        clauses.append(
            f"`{tool_name}` received empty value(s) for required argument(s): {named}. "
            "Those keys were present but blank — supply non-empty content "
            f"(do not re-emit the same empty string). Expected: {shapes}."
        )
    body = " ".join(clauses) if clauses else f"`{tool_name}` was called with incomplete arguments."
    return (
        f"(tool call not dispatched — {body} Re-emit the call with those "
        "arguments filled in; an identical call with empty arguments will be "
        "rejected again without running.)"
    )


_SAFE_TOOL_ARG_ALIASES: dict[str, dict[str, str]] = {
    "doc_read": {"page": "start_locator", "start_page": "start_locator", "end_page": "end_locator"},
    "read_source": {"locator": "page"},
}


def _schema_properties(definition: ToolDefinition) -> tuple[dict[str, dict[str, Any]], bool]:
    """Return `(properties_map, allow_additional)` for a ToolDefinition."""
    raw = definition.raw_parameters
    if isinstance(raw, dict):
        props = raw.get("properties")
        allow_extra = raw.get("additionalProperties", True) is not False
        if isinstance(props, dict):
            return {str(k): v for k, v in props.items() if isinstance(v, dict)}, allow_extra
        return {}, True
    props_map: dict[str, dict[str, Any]] = {}
    for p in definition.parameters:
        entry: dict[str, Any] = {"type": p.type}
        if p.enum:
            entry["enum"] = list(p.enum)
        props_map[p.name] = entry
    return props_map, False


def coerce_and_validate_tool_args(
    definition: ToolDefinition,
    args: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Safely coerce common weak-model type/alias slips and validate schema types & enums.

    - Preserves all server-injected private ``_*`` kwargs untouched.
    - Applies safe parameter aliases (e.g. ``doc_read(page="12")`` -> ``start_locator=12``).
    - Coerces clean numeric/boolean strings when schema expects integer/number/boolean.
    - Strips unknown hallucinated keys when schema defines fixed properties.
    - Returns ``(coerced_args, validation_errors)`` where empty errors means valid.
    """
    props, allow_extra = _schema_properties(definition)
    out = dict(args)
    errors: list[str] = []

    # 1. Safe alias normalization
    aliases = _SAFE_TOOL_ARG_ALIASES.get(definition.name, {})
    for alias, target in aliases.items():
        if alias in out and target in props and target not in out:
            out[target] = out.pop(alias)

    # 2. Strip unknown public keys when tool declares a concrete parameter schema
    if props and not allow_extra:
        for key in list(out.keys()):
            if not key.startswith("_") and key not in props:
                out.pop(key, None)

    # 3. Type coercion + enum & type validation
    for name, prop in props.items():
        if name not in out:
            continue
        val = out[name]
        if val is None:
            continue
        expected_type = str(prop.get("type") or "").lower()
        if expected_type == "integer":
            if isinstance(val, bool):
                errors.append(f"`{name}` must be an integer, not boolean")
            elif isinstance(val, str) and val.strip().lstrip("+-").isdigit():
                out[name] = int(val.strip())
                val = out[name]
            elif isinstance(val, float) and val.is_integer():
                out[name] = int(val)
                val = out[name]
            elif not isinstance(val, int):
                errors.append(f"`{name}` must be an integer (got {type(val).__name__})")
        elif expected_type == "number":
            if isinstance(val, bool):
                errors.append(f"`{name}` must be a number, not boolean")
            elif isinstance(val, str):
                try:
                    out[name] = float(val.strip())
                    val = out[name]
                except ValueError:
                    errors.append(f"`{name}` must be a number")
            elif not isinstance(val, (int, float)):
                errors.append(f"`{name}` must be a number (got {type(val).__name__})")
        elif expected_type == "boolean":
            if isinstance(val, str) and val.strip().lower() in {"true", "false"}:
                out[name] = val.strip().lower() == "true"
                val = out[name]
            elif not isinstance(val, bool):
                errors.append(f"`{name}` must be a boolean")
        elif expected_type == "array" and not isinstance(val, list):
            errors.append(f"`{name}` must be a list/array")
        elif expected_type == "object" and not isinstance(val, dict):
            errors.append(f"`{name}` must be an object/dict")

        enum_vals = prop.get("enum")
        if isinstance(enum_vals, list) and enum_vals and val not in enum_vals:
            if isinstance(val, str):
                ci_matches = [ev for ev in enum_vals if isinstance(ev, str) and ev.lower() == val.strip().lower()]
                if len(ci_matches) == 1:
                    out[name] = ci_matches[0]
                    continue
            allowed = " | ".join(str(v) for v in enum_vals)
            errors.append(f"`{name}` must be one of: {allowed} (got {val!r})")

    return out, errors
