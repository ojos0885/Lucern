# Lucern · 澄灯 Browser Clipper (Chrome / Edge MV3)

Zero-cloud, zero-security-compromise academic web clipper for **Lucern · 澄灯**.

## Security Architecture (`RT-03`)
- Uses a revocable, write-only `dt_clip_...` bearer token minted locally from **Lucern Settings -> Mobile & Sync**.
- Posts exclusively to `POST http://127.0.0.1:8001/api/clipper/ingest`.
- Chrome Private Network Access (`Access-Control-Allow-Private-Network: true`) is scoped strictly to `/api/clipper/ingest` and verified extension origins only — Lucern's local perimeter guard stays 100% intact for every other API route.

## Install Unpacked (Chrome / Edge / Brave / Arc)
1. Open `chrome://extensions` (or `edge://extensions`) and enable **Developer mode**.
2. Click **Load unpacked** and select this `dt-src/apps/browser-clipper/` directory.
3. Open Lucern **Settings -> Mobile & Sync -> Browser Clipper**, click **Mint Write-Only Token**, and paste the `dt_clip_...` token into the extension popup.
