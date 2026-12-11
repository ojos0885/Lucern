"""Capture real-time frames of one page through CDP.

Unlike the offscreen screenshot path this does not freeze time: each frame is
taken after the requested wall-clock delay, so the animation timing is the one
a user would actually see.
"""
import base64
import json
import sys
import time
import urllib.request

import websocket  # websocket-client


def targets(port):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as response:
        return json.load(response)


def main():
    port = int(sys.argv[1])
    url = sys.argv[2]
    outdir = sys.argv[3]
    times = [int(value) for value in sys.argv[4:]] or [0, 300, 700, 1100, 1600, 2100]

    page = next(item for item in targets(port) if item["type"] == "page")
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=20)
    counter = {"id": 0}

    def call(method, **params):
        counter["id"] += 1
        message = {"id": counter["id"], "method": method, "params": params}
        ws.send(json.dumps(message))
        while True:
            reply = json.loads(ws.recv())
            if reply.get("id") == counter["id"]:
                return reply

    call("Page.enable")
    call("Page.navigate", url=url)
    time.sleep(0.15)

    started = time.monotonic()
    for moment in times:
        target = started + moment / 1000.0
        delay = target - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        shot = call("Page.captureScreenshot", format="png", captureBeyondViewport=False)
        data = base64.b64decode(shot["result"]["data"])
        path = f"{outdir}/frame-{moment}.png"
        with open(path, "wb") as handle:
            handle.write(data)
        print(f"{moment} ms -> {len(data)} bytes")

    ws.close()


if __name__ == "__main__":
    main()
