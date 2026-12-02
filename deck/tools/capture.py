"""Capture real screenshots of the running app through Chrome's DevTools protocol.
usage: capture.py OUTDIR  (reads a JSON list of shots from stdin)
each shot: {"name", "url", "w", "h", "wait", "js" (optional, run before waiting), "after" (optional js run after wait)}
"""
import base64, json, os, subprocess, sys, time, urllib.request
import websocket

out = sys.argv[1]
shots = json.load(sys.stdin)
port = 9333
import tempfile
prof = tempfile.mkdtemp(prefix="inlet-capture-")   # never inside the project
chrome = subprocess.Popen(["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "--headless=new", f"--remote-debugging-port={port}",
                           f"--user-data-dir={prof}", "--hide-scrollbars", "--no-first-run", "--window-size=1440,900", "about:blank"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        try:
            tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
            page = next(t for t in tabs if t["type"] == "page"); break
        except Exception:
            time.sleep(0.3)
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], max_size=None)
    n = [0]
    def call(method, **params):
        n[0] += 1; mid = n[0]
        ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == mid:
                return msg.get("result", {})
    call("Page.enable"); call("Runtime.enable")
    for s in shots:
        w, h, dpr = s.get("w", 1440), s.get("h", 900), s.get("dpr", 2)
        call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=dpr, mobile=w < 600)
        call("Page.navigate", url=s["url"]); time.sleep(1.2)
        if s.get("js"):
            call("Runtime.evaluate", expression=s["js"], awaitPromise=True)
        time.sleep(s.get("wait", 3))
        if s.get("after"):
            call("Runtime.evaluate", expression=s["after"], awaitPromise=True); time.sleep(s.get("wait2", 1.5))
        r = call("Page.captureScreenshot", format="png", captureBeyondViewport=False)
        open(os.path.join(out, s["name"] + ".png"), "wb").write(base64.b64decode(r["data"]))
        print("shot", s["name"])
finally:
    chrome.terminate()
