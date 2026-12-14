"""Retake a few chapter B shots (the continuation finished on retry; tidier labels)."""
import asyncio
from playwright.async_api import async_playwright
from kit import BASE, EXE, api, load_state, shot
from ch_b_tree import open_take


async def main():
    st = load_state()
    pid, a, e = st["pid"], st["take_a"], st["continued"]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=EXE)
        pg = await b.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5)
        await pg.goto(f"{BASE}/?song={pid}")
        await pg.wait_for_selector(f".node[data-node='{e}']")
        await pg.wait_for_timeout(1500)
        await shot(pg, "b18-continued", f".node[data-node='{e}']", "The recording, then ACE Music carrying it on")
        await open_take(pg, a)
        await shot(pg, "b04-take-panel", "#takePanel .body", "Click a take for everything about it", pad=0)
        box = await pg.locator("#wave").bounding_box()
        secs = (await api(pg, f"/api/projects/{pid}/nodes/{a}/peaks"))["seconds"]
        x = lambda t: box["x"] + box["width"] * t / secs
        await pg.mouse.move(x(8), box["y"] + 40); await pg.mouse.down(); await pg.mouse.move(x(20), box["y"] + 40, steps=8); await pg.mouse.up()
        await pg.wait_for_timeout(500)
        await shot(pg, "b07-region", "[data-wv='regvideo']", "Save the region as a video (or MP3)")
        await shot(pg, "b05-waveform", "#wave", "Tap to set a point, drag to pick a region")
        await pg.select_option("#masterSel", "streaming")
        await pg.wait_for_function("document.querySelector('#loudLine').textContent.includes('LUFS')", timeout=60000)
        await shot(pg, "b08-finish", "#loudLine", "Loudness (EBU R128) and a finishing preset for downloads")
        await pg.select_option("#masterSel", "natural")
        await shot(pg, "b10-extend", "[data-wv='extend']", "Continue past the end, or use this take as a sound reference")
        await pg.mouse.click(x(15), box["y"] + 40)
        await shot(pg, "b06-redo", "[data-wv='redo']", "Keep everything before the point, write the rest again")
        await pg.locator("#scoreView").scroll_into_view_if_needed()
        await shot(pg, "b09-score", "#scoreView", "The take's score: edit it and branch, or download it as MIDI")
        await shot(pg, "b15-download", "#takeFoot", "Save video (under 5 MB, Photos and X), 9:16, a short clip, or audio only", pad=2)
        await pg.locator("#takePanel [data-close]").first.click()
        await pg.click("#cmpBtn")
        await pg.wait_for_selector("#cmpPanel[open] .cmp-tile")
        await pg.wait_for_timeout(1200)
        await shot(pg, "b12-compare", "#cmpTiles", "Keys 1–4 switch between takes at the same moment; star the best")
        await pg.locator("#cmpPanel [data-close]").first.click()
        await pg.click("#tools2 button[data-panel='lyrics']")
        await pg.wait_for_timeout(1000)
        await shot(pg, "a08-lyrics-draft", "#lyricsText", "The Ghost's draft opens in the editor: change anything")
        await b.close()

asyncio.run(main())
