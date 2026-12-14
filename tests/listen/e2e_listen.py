"""End to end in the real app: upload a recording, press "Describe it", and check the brief the Ghost filled in
(style, instruments, ACE caption in the style panel, section notes), with screenshots.

    e2e_listen.py <file.mp3> [<file.mp3> ...]
"""
import asyncio
import json
import sys
import time
import urllib.request
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "tutorial"))
from kit import BASE, EXE, shot  # noqa: E402

OUT = ROOT / "data" / "listen" / "e2e"


def api(path):
    with urllib.request.urlopen(BASE + path, timeout=60) as r:
        return json.loads(r.read())


async def one(b, f: Path):
    pg = await b.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.25)
    await pg.goto(BASE)
    await pg.fill("#idea", f"a new piece like my recording {f.stem}")
    await pg.click("#ideaForm button")
    await pg.wait_for_selector("#lines .line.ghost")
    await pg.wait_for_timeout(1500)
    pid = await pg.evaluate("new URLSearchParams(location.search).get('song')")
    await pg.set_input_files("#file", str(f))
    btn = "#lines .line.ghost:not(.old) .acts button:text-matches('^Describe it', 'i')"
    await pg.wait_for_selector(btn, timeout=180000)
    t0 = time.time()
    await pg.click(btn)
    await pg.wait_for_selector("#lines .line.ghost:not(.old) .acts button:text-matches('^Make 3 takes', 'i')", timeout=3600000)
    secs = round(time.time() - t0, 1)
    await pg.wait_for_timeout(1200)
    OUT.mkdir(parents=True, exist_ok=True)
    await pg.screenshot(path=str(OUT / f"{f.stem}-heard.png"))
    b2 = api(f"/api/projects/{pid}")["brief"]
    await pg.click("#tools2 button[data-panel='style']")
    await pg.wait_for_selector("#stylePanel[open]")
    await pg.wait_for_timeout(800)
    free_in_panel = await pg.input_value("#sFree")
    await pg.locator("#sFree").scroll_into_view_if_needed()
    await pg.screenshot(path=str(OUT / f"{f.stem}-style-panel.png"))
    await pg.close()
    return {"file": f.name, "pid": pid, "listen_s": secs, "style": b2.get("style"), "instruments": b2.get("instruments"),
            "free": b2.get("free"), "free_in_style_panel": free_in_panel == (b2.get("free") or ""), "lyrics": b2.get("lyrics"),
            "heard_model": (b2.get("heard") or {}).get("caption", "")[:80] and "acestep-captioner"}


async def main():
    files = [Path(x) for x in sys.argv[1:]]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=EXE)
        out = []
        for f in files:
            r = await one(b, f)
            out.append(r)
            print(json.dumps(r, indent=1)[:1500], flush=True)
        await b.close()
    (OUT / "result.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
