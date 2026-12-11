import json, time, urllib.request, base64
import websocket
port=19601
with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list") as r: page=[t for t in json.load(r) if t["type"]=="page"][0]
ws=websocket.create_connection(page["webSocketDebuggerUrl"], timeout=20)
i={"n":0}
def call(m,**p):
    i["n"]+=1; ws.send(json.dumps({"id":i["n"],"method":m,"params":p}))
    while True:
        r=json.loads(ws.recv())
        if r.get("id")==i["n"]: return r
call("Runtime.enable"); call("Page.enable"); call("Page.navigate",url="http://127.0.0.1:19502/?mock=fail&hold=1")
time.sleep(1.2)
print(call("Runtime.evaluate",expression="""(()=>{const b=document.getElementById('skip');const r=b.getBoundingClientRect();b.dispatchEvent(new PointerEvent('pointerdown',{clientX:r.left+r.width/2,clientY:r.top+r.height/2,bubbles:true}));return JSON.stringify({host:b.classList.contains('ripple-host'),dots:document.querySelectorAll('.ripple-dot').length,reduce:matchMedia('(prefers-reduced-motion: reduce)').matches})})()""",returnByValue=True))
time.sleep(0.12)
print(call("Runtime.evaluate",expression="JSON.stringify({dots:document.querySelectorAll('.ripple-dot').length, box:(()=>{const d=document.querySelector('.ripple-dot');if(!d)return null;const s=getComputedStyle(d);return {w:s.width,h:s.height,opacity:s.opacity,transform:s.transform}})()})",returnByValue=True))
ws.close()
