"""Tutorial chapters C-G, for real, on the demo song (one heavy job at a time, through the app's own gates):
covers + Images tab (Ming), music video (H3 through the Imagination Studio's queue), Live, Magenta, Talk.

    python ch_cdefg.py covers|images|video|live|magenta|voice
"""
import asyncio, sys, time
from playwright.async_api import async_playwright
from kit import BASE, EXE, api, load_state, save_state, shot, wait_nodes

IPAD_UA = "Mozilla/5.0 (iPad; CPU OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Mobile/15E148 Safari/604.1"


async def take_panel(pg, pid, nid):
    await pg.goto(f"{BASE}/?song={pid}")
    await pg.wait_for_selector(f".node[data-node='{nid}']")
    await pg.locator(f".node[data-node='{nid}'] .label").click()
    await pg.wait_for_selector("#takePanel[open]")
    await pg.wait_for_timeout(1500)


async def main(phase):
    st = load_state()
    pid, a = st["pid"], st["take_a"]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=EXE, args=["--autoplay-policy=no-user-gesture-required", "--use-fake-ui-for-media-stream"])
        pg = await b.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5)
        if phase == "covers":
            await take_panel(pg, pid, a)
            await pg.locator("#coverCard").scroll_into_view_if_needed()
            await shot(pg, "c01-propose", "[data-cv='propose']", "The Ghost proposes cover concepts from the song")
            await pg.click("[data-cv='propose']")
            await pg.wait_for_function("document.querySelectorAll('#coverList .card, #coverCard .card').length >= 2", timeout=600000)
            await pg.wait_for_selector("[data-cv='render']", timeout=60000)
            await pg.click("[data-cv='render']")
            # watch Ming: loading, then each cover as it is drawn
            t0 = time.time()
            while time.time() - t0 < 2400:
                v = await api(pg, f"/api/projects/{pid}")
                cs = v["nodes"][a].get("covers") or []
                if any(c["status"] == "drawing" for c in cs) and not st.get("shot_drawing"):
                    await take_panel(pg, pid, a); await pg.locator("#coverCard").scroll_into_view_if_needed()
                    await shot(pg, "c02-drawing", "#coverCard", "ACE pauses, Ming loads, then draws each cover in turn", pad=0)
                    st["shot_drawing"] = True
                if cs and all(c["status"] in ("done", "failed") for c in cs):
                    break
                await asyncio.sleep(10)
            await take_panel(pg, pid, a); await pg.locator("#coverCard").scroll_into_view_if_needed()
            await shot(pg, "c03-covers", "#coverCard", "Use this cover: it goes into the tree, the video and the MP3", pad=0)
            if not st.get("shot_drawing"):
                print("no 'drawing' moment was caught")
        if phase == "images":
            await pg.goto(BASE); await pg.click("#tabs [data-tab='images']")
            await pg.wait_for_selector("#gallery .tile"); await pg.wait_for_timeout(1500)
            await shot(pg, "c04-images-tab", "#gallery", "Every picture and cover", pad=0)
            await pg.fill("#imgPrompt", "A poster for a lighthouse concert called 'Signals at Dusk', a white lighthouse on a cliff at sunset, elegant serif lettering")
            await shot(pg, "c05-image-form", "#imgForm", "Pictures without a song: describe, pick a shape, Draw")
            await pg.locator("#gallery .tile img").first.click()
            await pg.wait_for_selector("#imgPanel[open]"); await pg.wait_for_timeout(1200)
            await pg.locator("#useBtn").scroll_into_view_if_needed()
            await shot(pg, "c06-image-detail", "#useBtn", "Use any picture as a take's cover")
        if phase == "video":
            await take_panel(pg, pid, a)
            await pg.locator("#mvCard").scroll_into_view_if_needed()
            ids0 = {x["id"] for x in (await api(pg, f"/api/projects/{pid}"))["nodes"][a].get("videos") or []}
            await pg.click("[data-mv='propose']")
            t0 = time.time()
            while time.time() - t0 < 900 and not {x["id"] for x in (await api(pg, f"/api/projects/{pid}"))["nodes"][a].get("videos") or []} - ids0:
                await asyncio.sleep(5)
            await take_panel(pg, pid, a); await pg.locator("#mvCard").scroll_into_view_if_needed()
            await shot(pg, "d01-storyboards", "#mvCard", "Two storyboards, each a list of shots that covers the song", pad=0)
            await pg.locator("[data-mv='render']").last.click()
            await pg.wait_for_timeout(15000)
            await take_panel(pg, pid, a); await pg.locator("#mvCard").scroll_into_view_if_needed()
            await shot(pg, "d02-rendering", "#mvCard .chip", "Clips render one by one in the Imagination Studio's queue")
            t0 = time.time()
            while time.time() - t0 < 5400:
                v = await api(pg, f"/api/projects/{pid}")
                vs = [x for x in v["nodes"][a].get("videos") or [] if x["status"] in ("rendering", "queued", "done", "failed")]
                if vs and vs[0]["status"] in ("done", "failed"):
                    break
                await asyncio.sleep(20)
            await take_panel(pg, pid, a); await pg.locator("#mvCard video").scroll_into_view_if_needed()
            await shot(pg, "d03-done", "#mvCard video", "Cut to the song, under 5 MB")
            save_state(video_done=vs[0]["status"])
        if phase == "live":
            await pg.goto(BASE); await pg.click("#tabs [data-tab='live']"); await pg.wait_for_timeout(1500)
            await shot(pg, "e01-live-tab", "#viewLive .grid2", "Style, temperature, follow-my-notes, drums")
            await pg.fill("#liveStyle", "dreamy music box and soft pads")
            await pg.click("#liveStart")
            await pg.wait_for_function("document.querySelector('#liveState').textContent === 'playing' || /memory|busy|ended|not/i.test(document.querySelector('#liveState').textContent)", timeout=300000)
            print("live:", await pg.locator("#liveState").text_content())
            await pg.click("#liveRec")
            for n in (60, 64, 67, 72, 67, 64):
                await pg.locator(f"#piano [data-n='{n}']").dispatch_event("pointerdown", {"pointerId": 1})
                await pg.wait_for_timeout(450)
                await pg.locator(f"#piano [data-n='{n}']").dispatch_event("pointerup", {"pointerId": 1})
            await pg.locator("#piano [data-n='64']").dispatch_event("pointerdown", {"pointerId": 2})
            await shot(pg, "e02-playing", "#piano", "Play the keys (or a MIDI keyboard): the music follows")
            await pg.locator("#piano [data-n='64']").dispatch_event("pointerup", {"pointerId": 2})
            await pg.wait_for_timeout(3000)
            await pg.evaluate(f"history.replaceState(null, '', '/?tab=live&song={pid}')")
            await pg.click("#liveSave"); await pg.wait_for_timeout(3000)
            print("live save:", await pg.locator("#liveState").text_content())
            await pg.click("#liveStop")
            ipad = await b.new_context(viewport={"width": 820, "height": 1180}, device_scale_factor=2, is_mobile=True, has_touch=True, user_agent=IPAD_UA)
            await ipad.add_init_script("delete Navigator.prototype.requestMIDIAccess;")
            pi = await ipad.new_page(); await pi.goto(BASE + "/?tab=live"); await pi.wait_for_timeout(2000)
            await shot(pi, "e03-ipad", "#midiBox", "No Web MIDI in Safari on iPad: the page says so")
        if phase == "magenta":
            await pg.goto(BASE); await pg.click("#tabs [data-tab='magenta']"); await pg.wait_for_selector("#jamList")
            await pg.fill("#jamPrompt", "warm marimba and soft hand drums"); await pg.select_option("#jamSecs", "15"); await pg.select_option("#jamDrums", "on")
            await shot(pg, "f01-magenta", "#jamForm", "A style, a length, drums, then Jam")
            before = await pg.locator("#jamList .card audio").count()
            await pg.click("#jamForm button[type=submit]")
            await pg.wait_for_function(f"document.querySelectorAll('#jamList .card audio').length > {before}", timeout=900000)
            await pg.wait_for_timeout(1500)
            await shot(pg, "f02-jams", "#jamList .card", "Play, Download, or Send to song")
        if phase == "voice":
            await pg.goto(f"{BASE}/?song={pid}"); await pg.wait_for_selector(".node"); await pg.wait_for_timeout(1500)
            await shot(pg, "g01-talk", "#mic", "Hold Talk and speak; the Ghost answers")
        await b.close()

if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
