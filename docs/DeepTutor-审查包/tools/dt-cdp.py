"""Minimal Chrome DevTools Protocol client for the DeepTutor window.

The desktop client is an Edge `--app=` window; the only way to read what the
reader component is actually doing is to talk to it over CDP.  The launcher
passes `--remote-debugging-port=9333`, so every call here attaches to the page
that is already open instead of starting its own browser.

Usage:
    python tools/dt-cdp.py eval "document.title"
    python tools/dt-cdp.py goto "http://127.0.0.1:3782/"
    python tools/dt-cdp.py shot preview/out.png
    python tools/dt-cdp.py cookie <jwt>
"""

from __future__ import annotations

import asyncio
import base64
import json
import sys
import urllib.request

import websockets

PORT = 9333
BASE = f"http://127.0.0.1:{PORT}"


def page_target() -> dict:
    with urllib.request.urlopen(f"{BASE}/json/list", timeout=10) as response:
        targets = json.load(response)
    pages = [t for t in targets if t.get("type") == "page"]
    if not pages:
        raise SystemExit("no page target on the debug port")
    return pages[0]


class Session:
    def __init__(self, ws) -> None:
        self.ws = ws
        self.next_id = 0

    async def call(self, method: str, **params):
        self.next_id += 1
        message_id = self.next_id
        await self.ws.send(json.dumps({"id": message_id, "method": method, "params": params}))
        while True:
            raw = await self.ws.recv()
            data = json.loads(raw)
            if data.get("id") == message_id:
                if "error" in data:
                    raise RuntimeError(f"{method}: {data['error']}")
                return data.get("result", {})


async def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else "eval"
    argument = sys.argv[2] if len(sys.argv) > 2 else ""
    target = page_target()
    async with websockets.connect(target["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws:
        session = Session(ws)
        if command == "eval":
            result = await session.call(
                "Runtime.evaluate",
                expression=argument,
                returnByValue=True,
                awaitPromise=True,
            )
            value = result.get("result", {}).get("value")
            print(json.dumps(value, ensure_ascii=False, indent=2))
        elif command == "goto":
            await session.call("Page.enable")
            await session.call("Page.navigate", url=argument)
            print("navigated")
        elif command == "shot":
            await session.call("Page.enable")
            data = await session.call("Page.captureScreenshot", format="png")
            with open(argument, "wb") as fh:
                fh.write(base64.b64decode(data["data"]))
            print("saved", argument)
        elif command == "pre":
            await session.call("Page.enable")
            await session.call(
                "Page.addScriptToEvaluateOnNewDocument",
                source=argument,
            )
            print("prescript registered")
        elif command == "cookie":
            await session.call("Network.enable")
            await session.call(
                "Network.setCookie",
                name="dt_token",
                value=argument,
                domain="127.0.0.1",
                path="/",
                httpOnly=True,
            )
            print("cookie set")
        elif command == "front":
            await session.call("Page.bringToFront")
            print("brought to front")
        elif command == "url":
            print(target["url"])
        else:
            raise SystemExit(f"unknown command {command}")


if __name__ == "__main__":
    asyncio.run(main())
