"""Retake shots that showed other material from this machine (start list, gallery), with demo-only filtering."""
import asyncio
from playwright.async_api import async_playwright
from kit import BASE, EXE, shot

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=EXE)
        pg = await b.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5)
        await pg.goto(BASE); await pg.wait_for_timeout(2500)
        await pg.fill("#idea", "a lighthouse keeper who whistles to the passing ships at dusk")
        await shot(pg, "a01-idea", "#ideaForm", "1 · Tell the Ghost what the song is about, then Start")
        await pg.click("#tabs [data-tab='images']")
        await pg.wait_for_selector("#gallery .tile"); await pg.wait_for_timeout(1500)
        await shot(pg, "c04-images-tab", "#gallery", "Every picture and cover", pad=0)
        await pg.fill("#imgPrompt", "A poster for a lighthouse concert called 'Signals at Dusk', a white lighthouse on a cliff at sunset, elegant serif lettering")
        await shot(pg, "c05-image-form", "#imgForm", "Pictures without a song: describe, pick a shape, Draw")
        await pg.locator("#gallery .tile:visible img").first.click()
        await pg.wait_for_selector("#imgPanel[open]"); await pg.wait_for_timeout(1200)
        await shot(pg, "c06-image-detail", "#useBtn", "Use any picture as a take's cover")
        await b.close()

asyncio.run(main())
