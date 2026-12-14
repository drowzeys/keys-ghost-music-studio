import asyncio
from playwright.async_api import async_playwright
from kit import BASE, EXE, shot

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=EXE)
        pg = await b.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5)
        await pg.goto(BASE); await pg.click("#tabs [data-tab='magenta']"); await pg.wait_for_selector("#jamList .card"); await pg.wait_for_timeout(1500)
        await shot(pg, "f02-jams", "#jamList .card", "Play, Download, or Send to song")
        await b.close()

asyncio.run(main())
