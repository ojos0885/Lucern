# Local embedding service source

`scripts/local_embedding_server.py` is the controlled source for the existing
local embedding/reranking service. A reviewed release copies these exact bytes
to `<DEEPTUTOR_HOME>/local-embed/server.py`. Keep the previous file for rollback;
the desktop launcher and the user's model configuration need not change.

The isolated trial file under the release workspace's
`local-embed-candidate/server.py` must have the same SHA256 as this source.
It is a regular copy, not a link. The release manifest must bind both copies.

The service uses the existing environment's FastAPI, PyTorch, Transformers and
Sentence Transformers. Model weights are resolved from the existing explicit
`LOCAL_EMBED_MODEL` and `LOCAL_RERANK_MODEL` settings. Do not install packages or
download weights as an implicit part of deployment.

The local query protocol is advertised by `GET /health`. Clients only send
retrieval roles after compatible capability discovery. Query instruction
`qwen3-textbook-query-v1` applies to queries; document and legacy untyped inputs
retain the previous encoding behavior. External embedding providers are not
opted into this protocol.

When the desktop starts its book warm-up, it may send an empty
`POST /v1/local-retrieval/prepare` to a bound loopback model that advertises
`prepare_embedding: true`. The service returns HTTP 202 and a status of
`loading` or `ready`. Status probes alone do not load weights. The first
embedding request shares the same loader even if another request is cancelled.
The GPU presets for Qwen3-Embedding-0.6B and bge-reranker-base load their
CPU weights at the FP16 inference precision before moving them to CUDA.

`diagnostics: true` on embedding/reranking requests returns aggregate observed
token lengths. Otherwise the status is `not_sampled`, not zero truncation.
`POST /v1/token-diagnostics` uses loaded preprocessors only and performs no model
forward or weight loading. It returns no source text. Existing character-based
`usage` values are explicitly marked `estimated: true`; use the diagnostic
fields when measuring actual tokenization.

`LOCAL_RERANK_BATCH` optionally sets reranker batch size. When unset it inherits
`LOCAL_EMBED_BATCH`, preserving the existing service behavior. Neither the
embedding length limit nor the BGE pair limit is increased by this change.

Stop/start services only in the enclosing reviewed deployment procedure, after
checking current activity and recording exact owned process identities. This
file has no installer or service-control side effects when imported.
