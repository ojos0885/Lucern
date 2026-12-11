"""Read-only inventory of Python network calls and probable JS fetch call sites."""
import argparse
import ast
import ipaddress
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

PROJECT = Path(__file__).resolve().parents[4]
VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "request", "stream", "send"}
SDK_PARTS = {"chat.completions.create", "responses.create", "messages.create", "embeddings.create"}
CLIENTS = {"httpx.Client", "httpx.AsyncClient", "requests.Session", "aiohttp.ClientSession",
           "openai.OpenAI", "openai.AsyncOpenAI", "anthropic.Anthropic", "anthropic.AsyncAnthropic"}


def dotted(node):
    if isinstance(node, ast.Call):
        return dotted(node.func)
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = dotted(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def destination(value):
    if not isinstance(value, str):
        return "dynamic"
    if value.startswith("/") and not value.startswith("//"):
        return "relative"
    try:
        host = urlsplit(value).hostname
        if not host:
            return "dynamic"
        if host == "localhost" or host.endswith(".localhost"):
            return "loopback"
        try:
            return "loopback" if ipaddress.ip_address(host).is_loopback else "network"
        except ValueError:
            return "network"
    except ValueError:
        return "dynamic"


def python_sites(path):
    tree = ast.parse(path.read_text("utf-8-sig"), filename=path.name)
    aliases = {}
    nodes = list(ast.walk(tree))
    for item in nodes:
        if isinstance(item, ast.Import):
            for alias in item.names:
                aliases[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else alias.name.split(".")[0]
        elif isinstance(item, ast.ImportFrom):
            for alias in item.names:
                aliases[alias.asname or alias.name] = f"{item.module}.{alias.name}"

    def resolve(expr):
        name = dotted(expr)
        prefix, dot, tail = name.partition(".")
        return aliases.get(prefix, prefix) + dot + tail

    clients = set()
    sdk_aliases = {}
    for item in nodes:
        if isinstance(item, ast.Assign) and isinstance(item.value, ast.Attribute):
            method = resolve(item.value)
            if any(method.endswith("." + tail) for tail in SDK_PARTS):
                for target in item.targets:
                    sdk_aliases[dotted(target)] = method
        if isinstance(item, ast.Assign) and isinstance(item.value, ast.Call) and resolve(item.value.func) in CLIENTS:
            clients.update(dotted(target) for target in item.targets)
        if isinstance(item, (ast.With, ast.AsyncWith)):
            for entry in item.items:
                if isinstance(entry.context_expr, ast.Call) and resolve(entry.context_expr.func) in CLIENTS:
                    clients.add(dotted(entry.optional_vars))
    for item in nodes:
        if not isinstance(item, ast.Call):
            continue
        name = resolve(item.func)
        name = sdk_aliases.get(name, name)
        stem, _, verb = name.rpartition(".")
        http = stem in {"httpx", "requests", "aiohttp", *CLIENTS} | clients and verb in VERBS
        sdk = any(name.endswith("." + tail) for tail in SDK_PARTS)
        if not (http or sdk or name == "urllib.request.urlopen"):
            continue
        fields = set()
        url = next((arg.value for arg in item.keywords if arg.arg in {"url", "base_url"}), None)
        position = 1 if verb in {"request", "stream"} else 0
        if url is None and len(item.args) > position:
            url = item.args[position]
        for kw in item.keywords:
            if kw.arg is not None:
                fields.add(kw.arg)
                if kw.arg in {"json", "data", "params"} and isinstance(kw.value, ast.Dict):
                    fields.update(key.value for key in kw.value.keys if isinstance(key, ast.Constant)
                                  and isinstance(key.value, str) and re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,45}", key.value))
        yield {"line": item.lineno, "call": name, "destination": destination(getattr(url, "value", None)),
               "fields": sorted(fields), "dynamic_fields": any(kw.arg is None for kw in item.keywords),
               "confidence": "sdk-method" if sdk else "static"}


JS_FETCH = re.compile(r"""\bfetch\s*\(\s*(?:(['"])([^'"]{0,300})\1)?""")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", type=Path, help="Files or source directories, relative to dt-src")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    files, findings, failures = set(), [], []
    for entry in args.paths or [Path("deeptutor/services/llm/provider_core"), Path("web/lib")]:
        path = (PROJECT / entry).resolve()
        if not path.is_relative_to(PROJECT) or not path.exists():
            parser.error("Path must exist inside this application checkout")
        for item in (path.rglob("*") if path.is_dir() else [path]):
            if item.is_file() and item.resolve().is_relative_to(PROJECT) and item.suffix in {".py", ".ts", ".tsx", ".js", ".mjs", ".cjs"}:
                files.add(item)
    for file in sorted(files):
        relative = file.relative_to(PROJECT).as_posix()
        try:
            if file.suffix == ".py":
                rows = list(python_sites(file))
            else:
                source = file.read_text("utf-8-sig")
                rows = [{"line": source.count("\n", 0, match.start()) + 1, "call": "fetch",
                         "destination": destination(match[2]), "fields": [], "dynamic_fields": True, "confidence": "text-candidate"}
                        for match in JS_FETCH.finditer(source)]
            findings.extend({"file": relative, **row} for row in rows)
        except (OSError, SyntaxError, UnicodeError) as exc:
            failures.append({"file": relative, "error": type(exc).__name__})
    status = "INVENTORY" if files and not failures else "INCOMPLETE"
    if args.json:
        print(json.dumps({"status": status, "files_scanned": len(files), "findings": findings, "errors": failures}))
    else:
        print(f"{status}  {len(files)} files, {len(findings)} candidate call sites")
        for row in findings:
            print(f"{row['file']}:{row['line']}  {row['call']}  {row['destination']}  {','.join(row['fields'])}")
        for error in failures:
            print(f"{error['file']}  {error['error']}")
    return 0 if status == "INVENTORY" else 2


if __name__ == "__main__":
    sys.exit(main())
