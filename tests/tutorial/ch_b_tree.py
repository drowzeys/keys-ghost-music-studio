"""Tutorial chapter B, for real, on the demo song: branches, the take panel (waveform, redo, region, finishing, score),
extend, compare, go back, naming, downloads, uploads (original test MIDI and audio)."""
import asyncio, sys
from pathlib import Path
from playwright.async_api import async_playwright
from kit import BASE, EXE, ROOT, action_btn, api, ghost_says, load_state, save_state, shot, wait_nodes

FIX = ROOT / "tests" / "fixtures"


def newest(v, before, change=None):
    return [n for k, n in v["nodes"].items() if k not in before and (change is None or n["change"] == change)]


async def open_take(pg, nid):
    await pg.locator(f".node[data-node='{nid}'] .label").click()
    await pg.wait_for_selector("#takePanel[open]")
    await pg.wait_for_timeout(1500)


async def main():
    st = load_state()
    pid, a = st["pid"], st["take_a"]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=EXE, args=["--autoplay-policy=no-user-gesture-required"])
        pg = await b.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5)
        await pg.goto(f"{BASE}/?song={pid}")
        await pg.wait_for_selector(f".node[data-node='{a}']")
        await pg.wait_for_timeout(1500)
        await shot(pg, "b01-directions", "#lines .line.ghost:not(.old) .acts", "Make the Ghost's directions as the next round, or branch your own way")
        # same song, another style
        await pg.click("#tools2 button[data-panel='style']")
        await pg.wait_for_selector("#stylePanel[open]")
        await pg.fill("#sSub", "bossa nova")
        await pg.fill("#sMood", "breezy")
        await shot(pg, "b02-branch-style", "#styleBranch", "Same melody and chords, another style")
        before = set((await api(pg, f"/api/projects/{pid}"))["nodes"])
        await pg.click("#styleBranch")
        # same song, other instruments
        await pg.click("#tools2 button[data-panel='instruments']")
        await pg.wait_for_selector("#instrumentsPanel[open]")
        await pg.click("#ensembles button[data-ens='string quartet']")
        await shot(pg, "b03-branch-instruments", "#instBranch", "Same song, another band")
        await pg.click("#instBranch")
        await wait_nodes(pg, pid, lambda v: len([n for n in newest(v, before) if n["status"] in ("done", "failed")]) >= 2, 1800)
        # the take panel on take A
        await open_take(pg, a)
        await shot(pg, "b04-take-panel", "#takePanel .body", "Click a take for everything about it", pad=0)
        box = await pg.locator("#wave").bounding_box()
        secs = (await api(pg, f"/api/projects/{pid}/nodes/{a}/peaks"))["seconds"]
        x = lambda t: box["x"] + box["width"] * t / secs
        await pg.mouse.move(x(8), box["y"] + 40); await pg.mouse.down(); await pg.mouse.move(x(20), box["y"] + 40, steps=8); await pg.mouse.up()
        await shot(pg, "b05-waveform", "#wave", "Tap to set a point, drag to pick a region")
        await shot(pg, "b07-region", "[data-wv='regvideo']", "Save the region as a video (or MP3)")
        await pg.select_option("#masterSel", "streaming")
        await pg.wait_for_function("document.querySelector('#loudLine').textContent.includes('LUFS')", timeout=60000)
        await shot(pg, "b08-finish", "#loudLine", "Loudness (EBU R128) and a finishing preset for downloads")
        await pg.select_option("#masterSel", "natural")
        await pg.locator("#scoreView").scroll_into_view_if_needed()
        await shot(pg, "b09-score", "#scoreView", "The take's score: edit it and branch, or download it as MIDI")
        await shot(pg, "b10-extend", "[data-wv='extend']", "Continue past the end, or use this take as a sound reference")
        # redo from 0:15 (for real)
        await pg.locator("#waveCard").scroll_into_view_if_needed()
        box = await pg.locator("#wave").bounding_box()
        await pg.mouse.click(x(15), box["y"] + 40)
        await shot(pg, "b06-redo", "[data-wv='redo']", "Keep everything before the point, write the rest again")
        before = set((await api(pg, f"/api/projects/{pid}"))["nodes"])
        await pg.click("[data-wv='redo']")
        await wait_nodes(pg, pid, lambda v: [n for n in newest(v, before) if n["status"] in ("done", "failed")], 900)
        # extend take A by 60 s (the recording-into-ACE path)
        await open_take(pg, a)
        before2 = set((await api(pg, f"/api/projects/{pid}"))["nodes"])
        await pg.click("[data-wv='extend']")
        await wait_nodes(pg, pid, lambda v: [n for n in newest(v, before2, "continue") if n["status"] in ("done", "failed")], 1800)
        await pg.wait_for_timeout(2000)
        await shot(pg, "b11-redo-done", "#treePane", "Redone and extended takes are branches of their own", pad=0)
        # compare
        await pg.click("#cmpBtn")
        await pg.wait_for_selector("#cmpPanel[open] .cmp-tile")
        await pg.click("#cmpPlay"); await pg.wait_for_timeout(1200); await pg.keyboard.press("2"); await pg.wait_for_timeout(800)
        await shot(pg, "b12-compare", "#cmpTiles", "Keys 1–4 switch between takes at the same moment; star the best")
        await pg.locator("#cmpPanel [data-close]").first.click()
        # go back
        root = (await api(pg, f"/api/projects/{pid}"))["root"]
        await shot(pg, "b13-go-back", f".node[data-node='{root}'] button[data-goto], .node.active button[data-pick]", "Walk back to any taken node and branch again")
        await shot(pg, "b14-name", "#titleBtn", "Name the song: its hook, or the Ghost's ideas")
        await open_take(pg, a)
        await shot(pg, "b15-download", "#takeFoot", "Save video (under 5 MB, Photos and X), 9:16, a short clip, or audio only", pad=2)
        await pg.locator("#takePanel [data-close]").first.click()
        # uploads: an original MIDI file, then an original recording
        await pg.set_input_files("#file", str(FIX / "original-melody.mid"))
        await ghost_says(pg, "became a score", 120)
        await shot(pg, "b16-upload-midi", "#lines .line.ghost:not(.old)", "A MIDI file becomes a score ACE Music follows")
        await pg.set_input_files("#file", str(FIX / "original-melody.mp3"))
        await ghost_says(pg, "got original", 180)
        await shot(pg, "b17-upload-audio", "#lines .line.ghost:not(.old) .acts", "Cover it, continue it, use it as a sound reference, or match its tempo")
        before3 = set((await api(pg, f"/api/projects/{pid}"))["nodes"])
        await pg.click(await action_btn(pg, "Continue it"))
        v, got = await wait_nodes(pg, pid, lambda v: [n for n in newest(v, before3, "continue") if n["status"] in ("done", "failed")], 1800)
        await pg.wait_for_timeout(1500)
        await shot(pg, "b18-continued", f".node[data-node='{got[0]['id']}']", "The recording, then ACE Music carrying it on")
        save_state(continued=got[0]["id"])
        await b.close()

if __name__ == "__main__":
    asyncio.run(main())
