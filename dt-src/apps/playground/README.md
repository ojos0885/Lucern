# Lucern Static STEM Playground

Pure zero-backend, zero-install static web app exposing 14 flagship STEM units (10 CN STEM + 4 Apache-2.0 International Open-Core courses) directly from single-source Atlas bundles.

## Local Export & Build

1. Export the Playground bundle to a temporary directory:
   ```bash
   python dt-src/scripts/export_playground_bundle.py --out /tmp/lucern-pg-bundle
   ```
2. Build the static site (bundles offline KaTeX + verifies `< 180 KB` initial shell gzip, `0` external CDNs, and `0` `allow-same-origin`):
   ```bash
   node dt-src/apps/playground/build.mjs --out /tmp/lucern-pg-dist --bundle-dir /tmp/lucern-pg-bundle
   ```
3. Preview `/tmp/lucern-pg-dist` over any static HTTP server (e.g. `python -m http.server 14173 --directory /tmp/lucern-pg-dist`).

## Security & Budget Invariants

- **Sandboxed Visualizers**: Kit v2 HTML documents run inside `<iframe sandbox="allow-scripts" referrerpolicy="no-referrer" srcdoc="...">` with zero `allow-same-origin`.
- **Zero External CDNs**: KaTeX CSS, JS, `auto-render`, and `.woff2` fonts are bundled offline under `vendor/katex/`.
- **Zero Automatic Weight Fetches**: Opt-in WebGPU local AI follow-up fetches 0 bytes unless explicitly triggered by the user.
- **Clean Git Tree**: `dist/`, `vendor/`, and `bundle/` are excluded in `.gitignore`.
