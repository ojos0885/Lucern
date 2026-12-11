"""Trigger a DOM change through CDP and capture frames from that exact moment.

Used to verify a size transition: the snippet runs, then frames are taken at the
requested offsets measured from the snippet's completion.
"""
import base64
import json
import sys
import time
import urllib.request

import websocket


def targets(port):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as response:
        return json.load(response)


def main():
    port = int(sys.argv[1])
    url = sys.argv[2]
    outdir = sys.argv[3]
    snippet = sys.argv[4]
    offsets = [int(value) for value in sys.argv[5:]] or [0, 60, 120, 200, 320, 500]

    page = next(item for item in targets(port) if item["type"] == "page")
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=20)
    counter = {"id": 0}

    def call(method, **params):
        counter["id"] += 1
        ws.send(json.dumps({"id": counter["id"], "method": method, "params": params}))
        while True:
            reply = json.loads(ws.recv())
            if reply.get("id") == counter["id"]:
                return reply

    call("Page.enable")
    call("Runtime.enable")
    call("Page.navigate", url=url)
    time.sleep(1.0)

    outcome = call("Runtime.evaluate", expression=snippet, awaitPromise=True)
    value = outcome.get("result", {}).get("result", {}).get("value")
    if value is not None:
        print(f"snippet -> {value}")
    started = time.monotonic()

    for offset in offsets:
        delay = started + offset / 1000.0 - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        shot = call("Page.captureScreenshot", format="png")
        data = base64.b64decode(shot["result"]["data"])
        with open(f"{outdir}/reveal-{offset}.png", "wb") as handle:
            handle.write(data)
        measured = int((time.monotonic() - started) * 1000)
        print(f"offset {offset} ms (actual {measured} ms) -> {len(data)} bytes")

    ws.close()


if __name__ == "__main__":
    main()
