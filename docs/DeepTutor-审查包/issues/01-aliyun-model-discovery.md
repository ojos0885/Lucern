# Aliyun DashScope model discovery always returns HTTP 400 (`discovery_request` only matches the `dashscope` binding)

## Environment

- deeptutor **1.6.15** (PyPI wheel), Windows, Python 3.13.1
- Provider selected in Settings → Model catalog → **Embedding models** → **Aliyun DashScope** (internal binding `aliyun`)
- Default ports (backend 8001 / frontend 3782), single-user local install

## Summary

Adding an embedding model with the **Aliyun DashScope** provider can never use “Fetch model list” (`获取模型列表`): the request to `POST /api/settings/test-provider` comes back as

> 供应商返回错误，请检查地址或稍后重试 · HTTP 400

even though the same API key works fine against DashScope's model catalog **and** against the embedding endpoint the connection is configured for.

## Steps to reproduce

1. Settings → Model catalog → Embedding models → **Add model**.
2. Provider: **Aliyun DashScope**, paste a valid DashScope API key.
3. Click **Fetch model list**.
4. Observe `HTTP 400`.

Sanity check with the very same key (both succeed, so this is not auth or entitlement):

```bash
curl -s -H "Authorization: Bearer $DASHSCOPE_API_KEY" \
     "https://dashscope.aliyuncs.com/api/v1/models?page_no=1&page_size=5"
# → 200 {"success": true, "output": {"total": 359, ...}}
```

```bash
curl -s -X POST -H "Authorization: Bearer $DASHSCOPE_API_KEY" \
     -H "Content-Type: application/json" \
     -d '{"model":"qwen3-vl-embedding","input":{"contents":[{"text":"hello"}]}}' \
     "https://dashscope.aliyuncs.com/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding"
# → 200, 2560-dim vector
```

## Root cause

`deeptutor/services/settings/provider_probe.py`, `discovery_request()` (line 88):

```python
elif binding == "dashscope" and (parsed.hostname or "").endswith(".aliyuncs.com"):
    path = path.replace("/compatible-mode/v1", "/api/v1")
    if "/services/" in path:
        path = path.split("/services/", 1)[0]
    path += "/models"
else:
    path += "/models"
```

Two problems:

1. **Exact vendor-name match.** The embedding catalog registers this provider as **`aliyun`** (`services/config/provider_runtime.py`, `EmbeddingProviderSpec` entry `"aliyun"`, adapter `dashscope_native`, default model `qwen3-vl-embedding`), not `dashscope`. The special case is therefore skipped and the generic branch appends `/models` to the *inference* URL. That URL is
   `EMBEDDING_PROVIDER_DEFAULT_ENDPOINTS["aliyun"]` =
   `https://dashscope.aliyuncs.com/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding`,
   so the request becomes
   `https://dashscope.aliyuncs.com/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding/models`
   — a path that does not exist → 400.
2. **String surgery on the path is fragile.** The catalog lives at a fixed location for every DashScope host (`<host>/api/v1/models`) regardless of which inference endpoint the connection stores (compatible-mode, `/services/embeddings/...`, speech, …). Reconstructing it with `.replace()`/`.split()` only worked for the one shape it was written against.

`bailian` is accepted as a DashScope alias elsewhere in the codebase, so it has the same gap.

## Suggested fix

```python
name = str(binding or "").strip().lower().replace("-", "_")
if name == "ollama":
    path = path.removesuffix("/v1") + "/api/tags"
elif name in {"dashscope", "aliyun", "bailian"} and (
    parsed.hostname or ""
).endswith(".aliyuncs.com"):
    # The native catalog includes capability metadata and pagination and always
    # lives at <host>/api/v1/models, whatever inference endpoint is stored.
    path = "/api/v1/models"
    params = {"page_no": 1, "page_size": 100}
else:
    path += "/models"
    if binding == "openrouter":
        params["output_modalities"] = "all"
```

Full diff (`deeptutor/services/settings/provider_probe.py:88-108`):

```diff
-    if binding == "ollama":
+    name = str(binding or "").strip().lower().replace("-", "_")
+    if name == "ollama":
         path = path.removesuffix("/v1") + "/api/tags"
-    elif binding == "dashscope" and (parsed.hostname or "").endswith(".aliyuncs.com"):
+    elif name in {"dashscope", "aliyun", "bailian"} and (
+        parsed.hostname or ""
+    ).endswith(".aliyuncs.com"):
         # The official native catalog includes capability metadata and pagination.
-        path = path.replace("/compatible-mode/v1", "/api/v1")
-        if "/services/" in path:
-            path = path.split("/services/", 1)[0]
-        path += "/models"
+        path = "/api/v1/models"
         params = {"page_no": 1, "page_size": 100}
```

No other change is needed: the response parsing right below already understands the native shape (`payload["output"]["models"]`, `output["total"]`, `output["page_no"]`), so pagination over the 359-model catalog works as-is.

## Verification after applying the patch

- Unit cases for `discovery_request()`:
  - `("aliyun", ".../services/embeddings/multimodal-embedding/multimodal-embedding")` → `https://dashscope.aliyuncs.com/api/v1/models`
  - `("aliyun", ".../services/embeddings/text-embedding/text-embedding")` → same
  - `("dashscope", "https://dashscope.aliyuncs.com/compatible-mode/v1")` → same
  - `("bailian", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1")` → `https://dashscope-intl.aliyuncs.com/api/v1/models`
  - `("openai", ...)` and `("ollama", ...)` → unchanged
- Live probe through the backend endpoint (`POST /api/settings/test-provider`, `binding=aliyun`, `service=embedding`): `{"status": "connected", "models": [ …359 items… ], "warning": null}`, with `qwen3-vl-embedding`, `qwen3.7-text-embedding`, `text-embedding-v4`, … classified under `services: ["embedding"]`.

## Workaround for users on an unpatched build

Skip the button and type the model id manually: `qwen3-vl-embedding` (2560 dims, multimodal — good for textbooks with figures/formulas) or `qwen3.7-text-embedding` (1024 dims, text only).
