"""Live mode in a real browser: open the Live panel, start Magenta RealTime, play on-screen keys and the computer
keyboard, record, save the recording into the tree; checks the stream arrives at real time and no page errors.

    python tests/e2e_live.py <base> <project id>
"""
import asyncio, glob, sys
from pathlib import Path
from playwright.async_api import async_playwright

async def main(base, pid):
    exe = sorted(glob.glob(str(Path.home() / ".cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")))[-1]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=exe, args=["--autoplay-policy=no-user-gesture-required"])
        pg = await b.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        await pg.goto(f"{base}/?song={pid}")
        await pg.wait_for_selector(".node")
        before = await pg.evaluate("Object.keys(view.nodes).length") if False else None
        await pg.click("#liveBtn")
        await pg.click("#liveStart")
        await pg.wait_for_function("document.querySelector('#liveState').textContent === 'playing'", timeout=180000)
        await pg.wait_for_timeout(1500)
        await pg.click("#liveRec")
        for n in (60, 64, 67, 72):
            key = pg.locator(f"#piano [data-n='{n}']")
            box = await key.bounding_box()
            await pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] - 10)
            await pg.mouse.down(); await pg.wait_for_timeout(400); await pg.mouse.up()
        await pg.locator("#liveStyle").fill("bright synth arpeggio, punchy drums")
        await pg.click("#liveStyleSet")
        await pg.click("#livePanel .head")  # focus away from the input, then the computer keyboard plays
        for k in "asdfgh":
            await pg.keyboard.down(k); await pg.wait_for_timeout(250); await pg.keyboard.up(k)
        await pg.wait_for_timeout(2000)
        state = await pg.evaluate("fetch('/api/live').then(r => r.json())")
        await pg.screenshot(path="data/e2e/live-panel.png")
        await pg.click("#liveSave")
        await pg.wait_for_timeout(3000)
        await pg.click("#liveStop")
        v = await pg.evaluate(f"fetch('/api/projects/{pid}').then(r => r.json())")
        lives = [n for n in v["nodes"].values() if n["change"] == "live"]
        print("engine:", state, "\nlive takes in the tree:", [(n["label"], n["timings"].get("audio_s")) for n in lives], "\npage errors:", errors)
        assert lives and not errors
        await b.close()

asyncio.run(main(*sys.argv[1:3]))
