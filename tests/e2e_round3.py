"""Round 3 features in a real browser over https (Playwright, headless Chromium 1255):
waveform with point and region (save the region as video, redo from the point), EBU R128 loudness, finishing presets,
score as MIDI, compare up to four takes with keys 1-4, name the song, and an uploaded recording continued by ACE Music
through HoppouAI's encoder (original test material only).

    python tests/e2e_round3.py <base> <project with finished takes> <take id> <project with a round of takes>
"""
import asyncio, glob, json, subprocess, sys, time
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]

async def main(base, pid, nid, round_pid):
    exe = sorted(glob.glob(str(Path.home() / ".cache/ms-playwright/chromium_headless_shell-1255/*/chrome-headless-shell")))[-1]
    shots = ROOT / "data/e2e"; shots.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=exe, args=["--autoplay-policy=no-user-gesture-required"])
        ctx = await b.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=True)
        pg = await ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        api = lambda path: pg.evaluate("(p) => fetch(p).then(r => r.json())", path)
        # ---- the take panel: waveform, loudness, finishing, region, MIDI
        await pg.goto(f"{base}/?song={pid}")
        if "--from-compare" in sys.argv:
            raise_skip = True
        else:
            raise_skip = False
        await pg.wait_for_selector(f".node[data-node='{nid}']")
        if not raise_skip:
          await take_part(pg, api, pid, nid, shots)
        await compare_and_rest(pg, api, base, round_pid, shots, errors)
        await b.close()


async def take_part(pg, api, pid, nid, shots):
        await pg.locator(f".node[data-node='{nid}'] .label").click()
        await pg.wait_for_selector("#takePanel[open] #wave")
        await pg.wait_for_function("document.querySelector('#loudLine').textContent.includes('LUFS')", timeout=60000)
        print("loudness:", await pg.locator("#loudLine").text_content())
        await pg.select_option("#masterSel", "streaming")
        print("finish:", await pg.locator("#masterWhat").text_content())
        box = await pg.locator("#wave").bounding_box()
        secs = (await api(f"/api/projects/{pid}/nodes/{nid}/peaks"))["seconds"]
        x = lambda t: box["x"] + box["width"] * t / secs
        await pg.mouse.move(x(10), box["y"] + 40); await pg.mouse.down(); await pg.mouse.move(x(18), box["y"] + 40, steps=8); await pg.mouse.move(x(25), box["y"] + 40, steps=8); await pg.mouse.up()
        print("selection:", await pg.locator("#waveSel").text_content())
        await pg.locator("#takePanel .body").evaluate("e => e.scrollTop = 0")
        await pg.screenshot(path=str(shots / "r3-take-panel.png"))
        async with pg.expect_download(timeout=300000) as d:
            await pg.click('[data-wv="regvideo"]')
        dl = await d.value; out = shots / "r3-region.mp4"; await dl.save_as(out)
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout)
        print(f"region video: {out.stat().st_size} bytes, {dur:.1f} s")
        assert out.stat().st_size < 5_000_000 and 13 < dur < 17
        if await pg.locator('#takeFoot [data-tp="midi"]').count():
            async with pg.expect_download(timeout=60000) as d:
                await pg.click('#takeFoot [data-tp="midi"]')
            m = await d.value; mid = shots / "r3-score.mid"; await m.save_as(mid)
            print("score as MIDI:", mid.stat().st_size, "bytes, header", mid.read_bytes()[:4])
            assert mid.read_bytes()[:4] == b"MThd"
        # ---- redo from a point (20 s): a branch that keeps the first 20 s
        await pg.mouse.click(x(20), box["y"] + 40)
        print("point:", await pg.locator("#waveSel").text_content())
        before = set((await api(f"/api/projects/{pid}"))["nodes"])
        await pg.click('[data-wv="redo"]')
        t0 = time.time(); new = None
        while time.time() - t0 < 600:
            v = await api(f"/api/projects/{pid}")
            new = [n for k, n in v["nodes"].items() if k not in before]
            if new and new[0]["status"] in ("done", "failed"):
                break
            await asyncio.sleep(3)
        r = new[0]
        print("redo from 0:20:", r["label"], r["status"], "kept", r["spec"].get("retake"), json.dumps(r["timings"]))
        assert r["status"] == "done" and r["spec"]["retake"]["seconds"] == 20


async def compare_and_rest(pg, api, base, round_pid, shots, errors):
        # ---- compare up to four takes
        if "--only-continue" in sys.argv:
            return await continue_part(pg, api, base, shots, errors)
        await pg.goto(f"{base}/?song={round_pid}")
        await pg.wait_for_selector(".node")
        await pg.click("#cmpBtn")
        await pg.wait_for_selector("#cmpPanel[open] .cmp-tile")
        n_tiles = await pg.locator(".cmp-tile").count()
        await pg.click("#cmpPlay"); await pg.wait_for_timeout(1500)
        await pg.keyboard.press("2"); await pg.wait_for_timeout(1200)
        on = await pg.locator(".cmp-tile.on .num").text_content()
        muted = await pg.evaluate("window.__gmsCompare.audios.map(a => a.muted)")
        times = await pg.evaluate("window.__gmsCompare.audios.map(a => +a.currentTime.toFixed(1))")
        print(f"compare: {n_tiles} takes, hearing #{on}, muted {muted}, positions {times}")
        assert on == "2" and muted.count(False) == 1
        await pg.screenshot(path=str(shots / "r3-compare.png"))
        await pg.locator(".cmp-tile [data-cs]").nth(1).click()
        await pg.click("#cmpKeep"); await pg.wait_for_timeout(1500)
        print("keep:", await pg.locator("#cmpNote").text_content())
        await pg.locator("#cmpPanel [data-close]").first.click()
        v = await api(f"/api/projects/{round_pid}")
        for k, n in v["nodes"].items():  # put the hidden ones back (the test leaves the song as it found it)
            if n.get("hidden"):
                await pg.evaluate("([p, k]) => fetch('/api/projects/' + p + '/mark', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({node: k, hidden: false})})", [round_pid, k])
        # ---- name the song
        pg.once("dialog", lambda dlg: asyncio.ensure_future(dlg.accept("2")))
        await pg.click("#titleBtn"); await pg.wait_for_timeout(8000)
        print("named:", (await api(f"/api/projects/{round_pid}"))["title"])
        await continue_part(pg, api, base, shots, errors)


async def continue_part(pg, api, base, shots, errors):
        # ---- continue an uploaded recording (original test material)
        await pg.click("#newBtn")
        await pg.fill("#idea", "continue my little test melody")
        await pg.click("#ideaForm button")
        await pg.wait_for_selector("#lines .line.ghost")
        await pg.set_input_files("#file", str(ROOT / "tests/fixtures/original-melody.mp3"))
        await pg.wait_for_selector("#lines .line.ghost:not(.old) .acts button:text-matches('^Continue it')", timeout=120000)
        await pg.screenshot(path=str(shots / "r3-upload-actions.png"))
        await pg.locator("#lines .line.ghost:not(.old) .acts button:text-matches('^Continue it')").click()
        cpid = await pg.evaluate("new URLSearchParams(location.search).get('song')")
        t0 = time.time(); c = None
        while time.time() - t0 < 1200:
            v = await api(f"/api/projects/{cpid}")
            cs = [n for n in v["nodes"].values() if n["change"] == "continue"]
            if cs and cs[0]["status"] in ("done", "failed"):
                c = cs[0]; break
            await asyncio.sleep(5)
        print("continued:", c["status"], c.get("error"), json.dumps(c["timings"]))
        assert c["status"] == "done" and c["timings"]["audio_s"] > c["timings"]["kept_s"] + 30
        await pg.wait_for_timeout(2000)
        await pg.screenshot(path=str(shots / "r3-continued.png"))
        print("page errors:", errors)
        assert not errors

asyncio.run(main(*sys.argv[1:5]))
