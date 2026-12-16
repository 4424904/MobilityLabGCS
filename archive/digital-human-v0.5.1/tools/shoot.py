"""시안 렌더: python3 shoot.py jobs.json  (jobs: [{setup:{...}, shots:[{pose:{...}, out:"..."}]}])"""
import asyncio, json, sys, base64
from playwright.async_api import async_playwright
async def main(jobs, w, h):
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-proxy-server", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        pg = await b.new_page(viewport={"width": w, "height": h})
        pg.on("pageerror", lambda e: print("PAGEERR", e)); pg.on("console", lambda m: print("CONSOLE", m.text) if m.type in ("error", "warning") else None)
        await pg.goto("http://127.0.0.1:8790/studio.html"); await pg.wait_for_function("window.ready===true", timeout=60000)
        for j in jobs:
            print(await pg.evaluate("o=>setup(o)", j["setup"]) and "setup ok")
            await pg.wait_for_timeout(j.get("wait", 1500))
            for s in j["shots"]:
                await pg.evaluate("o=>pose(o)", s["pose"]); await pg.wait_for_timeout(200)
                await pg.evaluate("o=>pose(o)", s["pose"])
                d = await pg.evaluate("snap()"); open(s["out"], "wb").write(base64.b64decode(d.split(",")[1]))
        await b.close()
a = json.load(open(sys.argv[1])); asyncio.run(main(a["jobs"], a.get("w", 800), a.get("h", 1000)))
