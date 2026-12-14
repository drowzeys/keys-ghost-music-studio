"""The video walkthrough: a Playwright screen recording of the real app on the demo song, chapter by chapter, with
on-screen titles and captions. Writes data/tutorial/raw/*.webm and data/tutorial/chapters.json (chapter start times).
Nothing here renders: it shows what the chapter scripts made (Live mode is started for real, briefly)."""
import asyncio, json, time
from pathlib import Path
from playwright.async_api import async_playwright
from kit import BASE, DEMO_JS, EXE, ROOT, api, caption, hl, load_state

OUT = ROOT / "data" / "tutorial"
RAW = OUT / "raw"


async def main():
    st = load_state()
    pid, a = st["pid"], st["take_a"]
    RAW.mkdir(parents=True, exist_ok=True)
    for f in RAW.glob("*.webm"):
        f.unlink()
    chapters = []
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=EXE, args=["--autoplay-policy=no-user-gesture-required"])
        ctx = await b.new_context(viewport={"width": 1280, "height": 720}, record_video_dir=str(RAW), record_video_size={"width": 1280, "height": 720})
        await ctx.add_init_script("setInterval(" + DEMO_JS + ", 200);")  # only the demo's own material on screen
        pg = await ctx.new_page()
        t0 = time.monotonic()

        def chapter(title):
            chapters.append({"title": title, "t": round(time.monotonic() - t0, 1)})

        async def say(title, text, hold=3.5, sel=None, label=None):
            if sel:
                await hl(pg, sel, label)
            await caption(pg, title, text, hold)
            if sel:
                await hl(pg, None)

        await pg.goto(BASE); await pg.wait_for_timeout(1200)
        chapter("Intro")
        await say("Ghost Music Studio", "A song made with Boo, the Ghost, as a tree of takes. Songs by ACE Music.", 4)
        chapter("1 · Make a song")
        await pg.click("#idea"); await pg.keyboard.type("a lighthouse keeper who whistles to the passing ships at dusk", delay=35)
        await say("1 · Make a song", "Tell the Ghost what the song is about, then Start.", 3, "#ideaForm", "Your idea")
        await pg.goto(f"{BASE}/?song={pid}"); await pg.wait_for_selector(f".node[data-node='{a}']"); await pg.wait_for_timeout(1500)
        await say("1 · Make a song", "The Ghost asks about the style, the band and the lyrics, then makes a round of takes.", 4, "#lines", "The conversation")
        await pg.click("#tools2 button[data-panel='style']"); await pg.wait_for_selector("#stylePanel[open]")
        await say("1 · Style", "Set the style yourself: tempo, key, metre and length are hard controls; the rest are hints.", 4.5, "#stylePanel .grid2")
        await pg.locator("#stylePanel [data-close]").first.click()
        await pg.click("#tools2 button[data-panel='instruments']"); await pg.wait_for_selector("#instrumentsPanel[open]")
        await say("1 · Instruments", "Start from an ensemble, toggle groups, or exclude one (no drums).", 4, "#ensembles")
        await pg.locator("#instrumentsPanel [data-close]").first.click()
        await pg.click("#tools2 button[data-panel='lyrics']"); await pg.wait_for_selector("#lyricsPanel[open]")
        await say("1 · Lyrics", "Your own words, the Ghost's original lyrics, or instrumental. Section tags shape the song.", 4.5, "#lyricsText")
        await pg.locator("#lyricsPanel [data-close]").first.click()
        await pg.locator(f".node[data-node='{a}'] button[data-play]").click()
        await say("1 · Takes", "Each take is a node in the tree: play it, then pick the one you like.", 6, f".node[data-node='{a}']", "Take A")
        chapter("2 · The song tree")
        await say("2 · The song tree", "Branch the same song into another style or band, edit the lyrics or the score, or go back and branch again.", 5, "#treePane")
        await pg.locator(f".node[data-node='{a}'] .label").click(); await pg.wait_for_selector("#takePanel[open]"); await pg.wait_for_timeout(1500)
        box = await pg.locator("#wave").bounding_box()
        await pg.mouse.move(box["x"] + box["width"] * .2, box["y"] + 40); await pg.mouse.down()
        await pg.mouse.move(box["x"] + box["width"] * .5, box["y"] + 40, steps=20); await pg.mouse.up()
        await say("2 · Waveform", "Tap a point to redo from there, or drag a region to save it as a video or MP3.", 4.5, "#waveCard")
        await say("2 · Finishing", "EBU R128 loudness, and a finishing preset for downloads: streaming, loud, warm, bright.", 4.5, "#loudLine")
        await pg.locator("#scoreView").scroll_into_view_if_needed()
        await say("2 · Score", "The take's score: edit it and branch, or download it as MIDI.", 4, "#scoreView")
        await say("2 · Downloads", "Save video: the song over its cover, under 5 MB, ready for Photos and X.", 4, "#takeFoot")
        await pg.locator("#takePanel [data-close]").first.click()
        await pg.click("#cmpBtn"); await pg.wait_for_selector("#cmpPanel[open] .cmp-tile")
        await pg.click("#cmpPlay")
        for k in "1213":
            await pg.keyboard.press(k); await pg.wait_for_timeout(1300)
        await say("2 · Compare", "Up to four takes in sync: keys 1–4 switch at the same moment. Star the best.", 3, "#cmpTiles")
        await pg.click("#cmpPlay"); await pg.locator("#cmpPanel [data-close]").first.click()
        if st.get("continued"):
            await say("2 · Uploads", "Upload MIDI (it becomes the melody) or a recording: cover it, continue it, or use it as a sound reference.", 5,
                      f".node[data-node='{st['continued']}']", "A continued recording")
        chapter("3 · Cover image")
        await pg.locator(f".node[data-node='{a}'] .label").click(); await pg.wait_for_selector("#takePanel[open]"); await pg.wait_for_timeout(1200)
        await pg.locator("#coverCard").scroll_into_view_if_needed()
        await say("3 · Cover image", "Propose covers: the Ghost writes concepts, Ming-Image draws them one by one. Pick one for the take.", 5.5, "#coverCard")
        await pg.locator("#takePanel [data-close]").first.click()
        await pg.click("#tabs [data-tab='images']"); await pg.wait_for_selector("#gallery .tile"); await pg.wait_for_timeout(1200)
        await say("3 · Images tab", "Every picture and cover in one gallery, and pictures without a song.", 4.5, "#imgForm")
        await pg.locator("#gallery .tile:visible img").first.click(); await pg.wait_for_selector("#imgPanel[open]"); await pg.wait_for_timeout(1000)
        await say("3 · Images tab", "Full size, the prompt, Download, and Use as cover on any take.", 4, "#imgPanelBody")
        await pg.locator("#imgPanel [data-close]").first.click()
        chapter("4 · Music video")
        await pg.click("#tabs [data-tab='songs']"); await pg.wait_for_timeout(500)
        await pg.locator(f".node[data-node='{a}'] .label").click(); await pg.wait_for_selector("#takePanel[open]"); await pg.wait_for_timeout(1200)
        await pg.locator("#mvCard").scroll_into_view_if_needed()
        await say("4 · Music video", "Propose storyboards, render one: MiniMax H3 clips from the Imagination Studio's queue, cut to the song.", 5, "#mvCard")
        if await pg.locator("#mvCard video").count():
            await pg.locator("#mvCard video").scroll_into_view_if_needed()
            await pg.evaluate("document.querySelector('#mvCard video').play()")
            await say("4 · Music video", "The finished video, with the song as its sound.", 9, "#mvCard video")
            await pg.evaluate("document.querySelector('#mvCard video').pause()")
        await pg.locator("#takePanel [data-close]").first.click()
        chapter("5 · Live play")
        await pg.click("#tabs [data-tab='live']"); await pg.wait_for_timeout(1000)
        await say("5 · Live play", "Magenta RealTime plays as you go: steer it with the notes you hold, a style, drums.", 4.5, "#viewLive .grid2")
        await pg.click("#liveStart")
        await pg.wait_for_function("document.querySelector('#liveState').textContent === 'playing' || /memory|busy|ended|not/i.test(document.querySelector('#liveState').textContent)", timeout=240000)
        for n in (60, 64, 67, 72, 67, 64, 62, 65, 69, 72):
            await pg.locator(f"#piano [data-n='{n}']").dispatch_event("pointerdown", {"pointerId": 1})
            await caption(pg, "5 · Live play", "On-screen keys, computer keys A–K, or a MIDI keyboard. Record, then save it as a take.")
            await pg.wait_for_timeout(500)
            await pg.locator(f"#piano [data-n='{n}']").dispatch_event("pointerup", {"pointerId": 1})
        await pg.click("#liveStop")
        await say("5 · On an iPad", "Safari has no Web MIDI: use the on-screen keys there.", 3.5)
        chapter("6 · Magenta")
        await pg.click("#tabs [data-tab='magenta']"); await pg.wait_for_selector("#jamList .card"); await pg.wait_for_timeout(800)
        await say("6 · Magenta", "Jams without a song: a style, a length, drums. Play, download, or send to a song.", 5, "#jamForm")
        chapter("7 · Talk to the Ghost")
        await pg.click("#tabs [data-tab='songs']"); await pg.wait_for_timeout(800)
        await say("7 · Talk", "Hold Talk and say it: the Ghost hears you and answers.", 4, "#mic")
        await say("Ghost Music Studio", "Full picture tutorial: the ? Tutorial link in the header.", 4, "a[href='/tutorial']")
        await caption(pg, None, None)
        await pg.wait_for_timeout(800)
        await ctx.close(); await b.close()
    (OUT / "chapters.json").write_text(json.dumps(chapters, indent=1))
    print("recorded", sorted(RAW.glob("*.webm")), chapters)

if __name__ == "__main__":
    asyncio.run(main())
