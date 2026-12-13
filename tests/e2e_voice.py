"""The voice guide over the https address: a fake microphone (Chromium's fake capture device playing a synthesized
utterance) holds Talk, Whisper hears it, the Ghost answers, and its line is spoken with Kokoro (/api/tts).

    python tests/e2e_voice.py https://<host>:8447 utterance.wav
"""
import asyncio, glob, sys
from pathlib import Path
from playwright.async_api import async_playwright

async def main(base, wav):
    exe = sorted(glob.glob(str(Path.home() / ".cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")))[-1]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=exe, args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                                               f"--use-file-for-fake-audio-capture={wav}", "--autoplay-policy=no-user-gesture-required"])
        ctx = await b.new_context(permissions=["microphone"])
        pg = await ctx.new_page()
        tts = []
        pg.on("response", lambda r: tts.append((r.url.rsplit("/", 1)[-1], r.status)) if "/api/tts" in r.url or "/api/asr" in r.url else None)
        await pg.goto(base)
        print("secure context:", await pg.evaluate("window.isSecureContext"))
        await pg.click("#voiceBtn")  # voice on
        await pg.fill("#idea", "a lullaby for a sleepy lighthouse")
        await pg.click("#ideaForm button")
        await pg.wait_for_selector("#lines .line.ghost")
        box = await pg.locator("#mic").bounding_box()
        await pg.mouse.move(box["x"] + 5, box["y"] + 5); await pg.mouse.down()
        await pg.wait_for_timeout(4500)
        await pg.mouse.up()
        await pg.wait_for_function("[...document.querySelectorAll('#lines .line.you .bubble')].length > 0", timeout=60000)
        print("heard:", await pg.locator("#lines .line.you .bubble").first.text_content())
        await pg.wait_for_function("[...document.querySelectorAll('#lines .line.ghost')].length > 1", timeout=300000)
        print("ghost:", (await pg.locator("#lines .line.ghost .bubble").last.text_content())[:200])
        await pg.wait_for_timeout(6000)
        print("voice calls:", tts)
        await pg.screenshot(path="data/e2e/voice-https.png")
        await b.close()

asyncio.run(main(sys.argv[1], sys.argv[2]))
