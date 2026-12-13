"""End-to-end in a real browser (Playwright, headless Chromium) against the running app and ACE Music.

Path 1, the Ghost decides: idea -> "Propose some styles" -> pick A -> suggested ensemble -> the Ghost writes lyrics ->
"make the chorus catchier" -> approve -> two takes (the first streams while it is made) -> pick A -> branch "same
song, different instruments" (string quartet, no drums) -> a second-round take.
Path 2, the person decides: idea -> "I'll set the style" (panel) -> instrument picker (ensemble + exclude) -> own
lyrics (the Ghost reviews; nothing changes without OK) -> MIDI upload becomes the melody -> MP4 upload (its sound) ->
one take.

    python tests/e2e_browser.py [--base http://127.0.0.1:8790] [--shots data/e2e] [--path 1|2|both]
Screenshots go to --shots. Only original test material (tests/fixtures, made by scripts/make_test_inputs.py).
"""

import argparse
import asyncio
import glob
import json
import time
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
LYRICS = """[Verse 1 - Fingerpicked Guitar, Soft Vocal]
The kettle sings before the sun
The window fogs, the day's begun
I write your name in breath and steam
And watch it fade like half a dream

[Chorus - Full Band, Warm Harmonies]
Morning light, come slow, come slow
There's nowhere else I need to go
Morning light, come slow, come slow
Stay a while before you go

[Verse 2]
The radio hums an easy tune
The cat is curled in a square of noon
And every minute moving by
Is soft as feathers in the sky

[Chorus - Full Band, Warm Harmonies]
Morning light, come slow, come slow
There's nowhere else I need to go
Morning light, come slow, come slow
Stay a while before you go"""


def chromium():
    found = sorted(glob.glob(str(Path.home() / ".cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")))
    return found[-1] if found else None


class Run:
    def __init__(self, page, shots: Path):
        self.page, self.shots, self.t0, self.log = page, shots, time.time(), []

    def say(self, *a):
        line = f"[{time.time() - self.t0:6.1f}s] " + " ".join(str(x) for x in a)
        print(line, flush=True)
        self.log.append(line)

    async def shot(self, name):
        await self.page.screenshot(path=str(self.shots / f"{name}.png"))

    async def click_action(self, label, timeout=420):
        """Clicks the newest Ghost line's button whose text starts with ``label`` (waits for it)."""
        sel = f"#lines .line.ghost:not(.old) .acts button:text-matches('^{label}', 'i')"
        await self.page.wait_for_selector(sel, timeout=timeout * 1000)
        await self.page.locator(sel).first.click()
        self.say("clicked", label)

    async def ghost_says(self, pattern, timeout=420):
        await self.page.wait_for_function(
            "(p) => { const l = [...document.querySelectorAll('#lines .line.ghost .bubble')].pop(); return l && new RegExp(p, 'i').test(l.textContent); }",
            arg=pattern, timeout=timeout * 1000)
        text = await self.page.locator("#lines .line.ghost .bubble").last.text_content()
        self.say("Ghost:", text[:220])
        return text

    async def state(self):
        pid = await self.page.evaluate("new URLSearchParams(location.search).get('song')")
        return await self.page.evaluate("(p) => fetch('/api/projects/' + p).then(r => r.json())", pid)

    async def wait_takes(self, n_done, timeout=900):
        began = time.time()
        while time.time() - began < timeout:
            v = await self.state()
            takes = [x for x in v["nodes"].values() if x["parent"]]
            done = [x for x in takes if x["status"] == "done"]
            if len(done) >= n_done:
                return v
            if any(x["status"] == "failed" for x in takes):
                raise RuntimeError("a take failed: " + json.dumps([x.get("error") for x in takes if x["status"] == "failed"]))
            await asyncio.sleep(3)
        raise TimeoutError("takes did not finish")


async def path_agent(run: Run):
    p = run.page
    run.say("PATH 1: the Ghost proposes the style and writes the lyrics")
    await p.fill("#idea", "paper lanterns floating over a night market")
    await p.click("#ideaForm button")
    await run.ghost_says("style")
    await run.click_action("Propose some styles")
    await run.ghost_says("directions")
    await run.shot("p1-01-style-options")
    await run.click_action("Pick A")
    await run.ghost_says("band|suggest")
    await run.click_action("Sounds good")
    await run.ghost_says("words")
    await run.click_action("You write them")
    await run.ghost_says("draft")
    if await p.locator("#lyricsPanel[open]").count():
        await run.shot("p1-02-lyrics-draft")
        await p.locator("#lyricsPanel [data-close]").first.click()
    await run.click_action("Make the chorus catchier")
    await run.ghost_says("done|suggestion|brain")
    if await p.locator("#lyricsPanel[open]").count():
        await p.locator("#lyricsPanel [data-close]").first.click()
    await run.click_action("Approve")
    await run.ghost_says("brief")
    # shorter songs for the test: 60 s
    v = await run.state()
    style = dict(v["brief"]["style"]); style["duration"] = 60
    await p.evaluate("([pid, s]) => fetch('/api/projects/' + pid + '/brief', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({style: s})})", [v["id"], style])
    await run.click_action("Make 3 takes")
    await run.ghost_says("On it")
    # the first take streams while it is made: the player says so
    await p.wait_for_function("document.querySelector('#now').textContent.includes('streaming')", timeout=400_000)
    run.say("streaming playback started:", await p.locator("#now").text_content())
    await run.shot("p1-03-streaming")
    v = await run.wait_takes(1)
    await p.wait_for_timeout(1500)
    first = sorted((x for x in v["nodes"].values() if x["parent"] and x["status"] == "done"), key=lambda x: x["letter"])[0]
    run.say("take done:", first["letter"], first["label"], json.dumps(first["timings"]))
    await p.locator(f".node[data-node='{first['id']}'] button[data-play]").click()
    await p.wait_for_timeout(2500)
    playing = await p.evaluate("(() => { const a = [...document.querySelectorAll('audio')]; return null; })()")
    run.say("now:", await p.locator("#now").text_content())
    await run.shot("p1-04-take-done")
    await p.locator(f".node[data-node='{first['id']}'] button[data-pick]").click()
    await run.ghost_says("next|still being made|where we could go", 600)
    await run.shot("p1-05-directions")
    # branch: same song, different instruments (string quartet, no drums)
    await p.click("#tools2 button[data-panel='instruments']")
    await p.click("#ensembles button[data-ens='string quartet']")
    await run.shot("p1-06-instrument-picker")
    await p.click("#instBranch")
    await run.ghost_says("Branching")
    v = await run.wait_takes(2 + 0, 1200)  # A plus at least one more done
    deadline = time.time() + 900
    while time.time() < deadline:
        v = await run.state()
        branch = [x for x in v["nodes"].values() if x["change"] == "instruments" and x["depth"] == 2]
        if branch and branch[0]["status"] == "done":
            break
        await asyncio.sleep(4)
    branch = branch[0]
    run.say("branch take done:", branch["letter"], branch["label"], "score followed:", bool(branch["spec"].get("score")), json.dumps(branch["timings"]))
    await p.locator(f".node[data-node='{branch['id']}'] button[data-play]").click()
    await p.wait_for_timeout(2000)
    await run.shot("p1-07-branch-done")
    return v["id"]


async def path_custom(run: Run):
    p = run.page
    run.say("PATH 2: the person sets the style, the instruments and writes the lyrics; MIDI and MP4 uploads")
    await p.click("#newBtn")
    await p.fill("#idea", "a slow morning in a small kitchen")
    await p.click("#ideaForm button")
    await run.ghost_says("style")
    await run.click_action("I.ll set the style")
    await p.wait_for_selector("#stylePanel[open]")
    await p.select_option("#sGenre", "Folk & Country")
    await p.fill("#sSub", "indie folk")
    await p.fill("#sMood", "warm")
    await p.fill("#sGroove", "laid-back behind the beat")
    await p.select_option("#sVocal", "soft breathy vocal")
    await p.select_option("#sLang", "English")
    await p.fill("#sBpm", "96")
    await p.select_option("#sKey", "A minor")
    await p.select_option("#sTs", "4")
    await p.fill("#sDur", "60")
    await run.shot("p2-01-style-panel")
    await p.click("#styleUse")
    await run.ghost_says("band|suggest")
    await run.click_action("Let me pick")
    await p.wait_for_selector("#instrumentsPanel[open]")
    await p.click("#ensembles button[data-ens='acoustic folk']")
    await p.check(".group[data-group='drums & percussion'] [data-gex]")
    await p.click(".group[data-group='keys & piano'] [data-inst='upright piano']")
    await run.shot("p2-02-instruments")
    await p.click("#instUse")
    await run.ghost_says("words")
    await run.click_action("I.ll write my own")
    await p.wait_for_selector("#lyricsPanel[open]")
    await p.fill("#lyricsText", LYRICS)
    await run.shot("p2-03-own-lyrics")
    await p.click("#lyricsSubmit")
    said = await run.ghost_says("brief|suggestions|sing well")
    await run.shot("p2-04-lyrics-review")
    if "suggestion" in said.lower():
        await run.click_action("Keep mine")
        await run.ghost_says("brief")
    # uploads: MIDI becomes the melody, MP4's sound is read
    await p.set_input_files("#file", str(ROOT / "tests/fixtures/original-melody.mid"))
    await run.ghost_says("became a score")
    await run.shot("p2-05-midi-upload")
    await run.click_action("Use it as the melody")
    await run.ghost_says("score")
    await p.set_input_files("#file", str(ROOT / "tests/fixtures/original-melody.mp4"))
    await run.ghost_says("sound of the video|got")
    await run.click_action("Make a cover of it")
    await run.ghost_says("SheetSage2")
    await run.shot("p2-06-mp4-upload")
    await p.locator("#say").fill("ok, let's make one take")
    await p.click("#sendBtn")
    await run.ghost_says("brief|On it|takes")
    if await p.locator("#lines .line.ghost:not(.old) .acts button:text-matches('^Just one')").count():
        await run.click_action("Just one")
    await run.ghost_says("On it")
    v = await run.wait_takes(1)
    t = [x for x in v["nodes"].values() if x["parent"]][0]
    run.say("custom take done:", t["letter"], "score followed:", bool(t["spec"].get("score")), json.dumps(t["timings"]), json.dumps(t.get("plan") or {})[:200])
    await p.locator(f".node[data-node='{t['id']}'] button[data-play]").click()
    await p.wait_for_timeout(2000)
    await run.shot("p2-07-take")
    await p.locator(f".node[data-node='{t['id']}']").click()
    await p.wait_for_selector("#takePanel[open]")
    await p.wait_for_timeout(1500)
    await run.shot("p2-08-take-panel-score")
    await p.locator("#takePanel [data-close]").first.click()
    return v["id"]


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8790")
    ap.add_argument("--shots", default=str(ROOT / "data/e2e"))
    ap.add_argument("--path", default="both")
    ap.add_argument("--width", type=int, default=1440)
    a = ap.parse_args()
    shots = Path(a.shots); shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        b = await pw.chromium.launch(executable_path=chromium(), args=["--autoplay-policy=no-user-gesture-required"])
        page = await b.new_page(viewport={"width": a.width, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        await page.goto(a.base)
        run = Run(page, shots)
        out = {}
        if a.path in ("1", "both"):
            out["agent"] = await path_agent(run)
        if a.path in ("2", "both"):
            out["custom"] = await path_custom(run)
        run.say("page errors:", errors)
        (shots / "e2e-log.txt").write_text("\n".join(run.log) + "\n" + json.dumps(out) + "\n")
        await b.close()


asyncio.run(main())
