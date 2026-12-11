# Design note: MinerU 4.x against DeepTutor 1.6.15 (why we stayed on 3.4.5)

Status: **not migrated**. This note records what a migration would touch and
what we would do if a future DeepTutor release requires it.

## What changed in MinerU 4.0 (as of 4.0.12, 2026-10-11)

| Area | MinerU 3.4.5 (current) | MinerU 4.0.x |
|---|---|---|
| CLI | `mineru -p in.pdf -o outdir` | `mineru parse in.pdf --pages all -o out.md` or `mineru-kit parse in.pdf -o out.md` |
| Page range | all pages by default | **defaults to the first 10 pages**; `--pages all` required |
| Backend | `--backend pipeline/hybrid-engine` | tiers `flash/basic/standard/advanced` (standard+ uses a VLM) |
| Config | `MINERU_TOOLS_CONFIG_JSON` -> `mineru.json` | `$MINERU_HOME/config.yaml` (`MINERU_CONFIG` override); old json ignored |
| Output | `out/<stem>/auto/<stem>.md` + `<stem>_content_list.json` + `images/` | `markdown.md`, `middle_json.json`, `structured_content.json`, `images/` |
| Extras | `mineru[pipeline]`, `mineru[core]`, ... | base package, `mineru[torch]`, `mineru[full]` |
| HTTP API | `/file_parse`, `/tasks` | `/v1/health`, `/v1/uploads`, `/v1/parse/jobs`, `/v1/files` |

## Where DeepTutor couples to it

- `deeptutor/services/parsing/engines/mineru/local.py:220`
  builds `cmd = [mineru_cmd, "-p", str(source_file), "-o", str(temp_output)]`
  and appends `--backend <value>` from `DEEPTUTOR_MINERU_BACKEND`.
- `local.py:352` calls `load_ir(source_folder)`.
- `deeptutor/services/parsing/cache.py:162 load_ir()` looks for `auto/` or
  `hybrid_auto/` first, then globs `<stem>.md` and `<stem>_content_list.json`,
  images from `images/`.

So a 4.x install needs at least four changes: CLI shape, output mapping,
config file location, and model re-download (the 1.1 GB pipeline models are
tier-specific and not reusable).

## Compatibility risk

`mineru[torch]` requires `transformers>=5.10.1`. This deployment pins
`sentence-transformers 5.7.0` + `transformers 4.57.6` for the local embedding
model and reranker; upgrading transformers to 5.x would force re-validating
both. That is the single biggest blocker.

## Adapter plan (if it becomes necessary)

1. Install 4.x in a **separate venv** (`mineru[torch]>=4.0,<5`) so the main venv
   keeps `transformers 4.57.6`.
2. Ship a shim `mineru4-wrap.cmd` that translates the legacy call:

   ```
   mineru4-wrap.cmd -p <in.pdf> -o <outdir> --backend pipeline
     -> mineru-kit parse <in.pdf> --pages all -o <tmp>/out.md --tier standard
   ```

3. Normalise the output into the layout `load_ir()` expects:

   ```
   <outdir>/auto/<stem>.md                 <- markdown.md
   <outdir>/auto/<stem>_content_list.json  <- middle_json.json (reshaped)
   <outdir>/auto/images/                   <- images/
   ```

4. Point `DEEPTUTOR_MINERU_CLI_PATH` (or the local.py `mineru_cmd` value) at the
   shim. Rolling back is then a config change, not a reinstall.

## Why we did not do it now

Current 3.4.5 + `pipeline` + CUDA parses a 49-page Chinese maths lecture PDF in
**121 s (2.5 s/page)** with LaTeX-level formula fidelity (455 chunks, ~1%
degenerate). 4.0's headline gain is VLM-based layout understanding for messy
scans; our corpus is digital-born PDFs where the pipeline backend already wins.
The migration cost (four integration points + transformer pin conflict) is not
recovered by that.
