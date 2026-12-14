import asyncio
from playwright.async_api import async_playwright
from kit import BASE, EXE, load_state, shot
from ch_cdefg import take_panel

async def main():
    st = load_state(); pid, a = st["pid"], st["take_a"]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=EXE)
        pg = await b.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5)
        await pg.goto(BASE); await pg.click("#tabs [data-tab='magenta']"); await pg.wait_for_selector("#jamList .card"); await pg.wait_for_timeout(1200)
        await pg.fill("#jamPrompt", "warm marimba and soft hand drums"); await pg.select_option("#jamSecs", "15"); await pg.select_option("#jamDrums", "on")
        await shot(pg, "f01-magenta", "#jamForm", "A style, a length, drums, then Jam")
        await take_panel(pg, pid, a)
        v = pg.locator("#mvCard video")
        await v.scroll_into_view_if_needed()
        await pg.evaluate("""() => new Promise((ok) => { const v = document.querySelector('#mvCard video'); v.muted = true;
            const go = () => { v.currentTime = 14; v.addEventListener('seeked', () => ok(), {once: true}); };
            if (v.readyState >= 1) go(); else v.addEventListener('loadedmetadata', go, {once: true}); v.load && v.readyState < 1 && v.load(); })""")
        await pg.wait_for_timeout(800)
        await shot(pg, "d03-done", "#mvCard video", "Cut to the song, under 5 MB")
        await b.close()

asyncio.run(main())
