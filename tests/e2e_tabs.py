"""The Images, Magenta and Live tabs at phone width over https (Playwright, headless Chromium 1255).

    python tests/e2e_tabs.py <base> [--draw] [--jam] [--live]
--draw makes a real Ming-Image picture (pauses ACE ~10 min), --jam a real 15 s Magenta jam, --live starts Live mode.
The iPad case is checked by hiding Web MIDI and claiming an iPad user agent: the page must say why MIDI is missing.
"""
import asyncio, glob, sys, time
from pathlib import Path
from playwright.async_api import async_playwright

IPAD_UA = "Mozilla/5.0 (iPad; CPU OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Mobile/15E148 Safari/604.1"

async def main(base, flags):
    exe = sorted(glob.glob(str(Path.home() / ".cache/ms-playwright/chromium_headless_shell-1255/*/chrome-headless-shell")))[-1]
    shots = Path("data/e2e"); shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=exe, args=["--autoplay-policy=no-user-gesture-required"])
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True, has_touch=True)
        pg = await ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        await pg.goto(base)
        # Images tab
        await pg.click("#tabs [data-tab='images']")
        await pg.wait_for_selector("#gallery .tile, #gallery p")
        await pg.wait_for_timeout(1500)
        tiles = await pg.locator("#gallery .tile").count()
        print("gallery tiles:", tiles, "| state:", await pg.locator("#imgState").text_content())
        await pg.screenshot(path=str(shots / "tab-images.png"))
        if tiles:
            await pg.locator("#gallery .tile img").first.click()
            await pg.wait_for_selector("#imgPanel[open]")
            await pg.wait_for_timeout(1200)
            await pg.screenshot(path=str(shots / "tab-images-detail.png"))
            print("detail has download:", await pg.locator("#imgPanelFoot a[download]").count() > 0, "| use-as-cover:", await pg.locator("#useBtn").count() > 0)
            await pg.locator("#imgPanel [data-close]").first.click()
        if "--draw" in flags:
            await pg.fill("#imgPrompt", "A poster for a night concert called 'Paper Lanterns', glowing lanterns over a dark river, elegant serif lettering")
            await pg.select_option("#imgAspect", "1:1"); await pg.select_option("#imgN", "2")
            t0 = time.time(); await pg.click("#imgForm button[type=submit]")
            await pg.wait_for_function("[...document.querySelectorAll('#gallery .tile .wait')].length >= 1", timeout=60000)
            print("drawing started:", await pg.locator("#imgState").text_content())
            await pg.wait_for_function("!document.querySelector('#imgState').textContent.startsWith('Ming-Image:') && ![...document.querySelectorAll('#gallery .tile .wait')].length", timeout=1800000)
            print(f"images drawn in {time.time() - t0:.0f} s")
            await pg.screenshot(path=str(shots / "tab-images-drawn.png"))
        # Magenta tab
        await pg.click("#tabs [data-tab='magenta']")
        await pg.wait_for_selector("#jamList .card, #jamList p")
        print("magenta state:", await pg.locator("#jamState").text_content())
        if "--jam" in flags:
            await pg.fill("#jamPrompt", "bright marimba groove"); await pg.select_option("#jamSecs", "15"); await pg.select_option("#jamDrums", "on")
            before = await pg.locator("#jamList .card audio").count()
            t0 = time.time(); await pg.click("#jamForm button[type=submit]")
            await pg.wait_for_function(f"document.querySelectorAll('#jamList .card audio').length > {before}", timeout=600000)
            await pg.wait_for_function("!document.querySelector('#jamState').textContent.startsWith('Magenta is busy')", timeout=600000)
            print(f"jam ready in {time.time() - t0:.0f} s")
        await pg.wait_for_timeout(800)
        await pg.screenshot(path=str(shots / "tab-magenta.png"))
        # Live tab (this Chromium has Web MIDI)
        await pg.click("#tabs [data-tab='live']")
        await pg.wait_for_timeout(1500)
        print("live MIDI status (Chromium):", await pg.locator("#midiState").text_content())
        if "--live" in flags:
            await pg.click("#liveStart")
            await pg.wait_for_function("document.querySelector('#liveState').textContent === 'playing' || /memory|busy|ended|not/i.test(document.querySelector('#liveState').textContent)", timeout=240000)
            print('live state:', await pg.locator('#liveState').text_content())
            for n in (60, 64, 67):
                await pg.locator(f"#piano [data-n='{n}']").tap(); await pg.wait_for_timeout(300)
            await pg.click("#liveRec"); await pg.wait_for_timeout(4000); await pg.click("#liveSave"); await pg.wait_for_timeout(2500)
            print("live after save:", await pg.locator("#liveState").text_content())
            await pg.screenshot(path=str(shots / "tab-live-playing.png"))
            await pg.click("#liveStop")
        await pg.screenshot(path=str(shots / "tab-live.png"))
        # the iPad case: no Web MIDI, iPad user agent
        ipad = await b.new_context(viewport={"width": 820, "height": 1180}, is_mobile=True, has_touch=True, user_agent=IPAD_UA)
        await ipad.add_init_script("delete Navigator.prototype.requestMIDIAccess;")
        pi = await ipad.new_page()
        await pi.goto(base + "/?tab=live")
        await pi.wait_for_timeout(2000)
        msg = await pi.locator("#midiBox").text_content()
        print("iPad message:", msg[:160], "...")
        assert "Web MIDI" in msg and "iPad" in msg
        await pi.screenshot(path=str(shots / "tab-live-ipad.png"))
        sw = await pg.evaluate("document.documentElement.scrollWidth")
        print("phone scrollWidth:", sw, "| page errors:", errors)
        assert sw <= 392 and not errors
        await b.close()

asyncio.run(main(sys.argv[1], sys.argv[2:]))
