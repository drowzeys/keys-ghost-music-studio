"""Chapter C finish: the drawn covers, pick one, and see it on the take."""
import asyncio
from playwright.async_api import async_playwright
from kit import EXE, load_state, shot
from ch_cdefg import take_panel


async def main():
    st = load_state()
    pid, a = st["pid"], st["take_a"]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=EXE)
        pg = await b.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5)
        await take_panel(pg, pid, a)
        await pg.locator("#coverCard").scroll_into_view_if_needed()
        await pg.wait_for_timeout(1500)
        await shot(pg, "c02-drawn", "#coverCard", "Ming-Image draws each concept (ACE Music pauses meanwhile)", pad=0)
        btn = pg.locator("[data-cv='choose']").first
        await shot(pg, "c03-covers", "[data-cv='choose']", "Use this cover: it goes into the tree, the video and the MP3")
        await btn.click()
        await pg.wait_for_timeout(2500)
        await pg.locator("#takePanel [data-close]").first.click()
        await pg.wait_for_timeout(1500)
        await shot(pg, "c03b-cover-node", f".node[data-node='{a}']", "The chosen cover now shows on the take")
        await b.close()

asyncio.run(main())
