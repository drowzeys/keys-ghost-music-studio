"""Tutorial chapter A, for real: a fresh demo song made with the Ghost, step by step, with highlighted screenshots."""
import asyncio, sys
from playwright.async_api import async_playwright
from kit import BASE, EXE, action_btn, api, ghost_says, save_state, shot, wait_nodes

IDEA = "a lighthouse keeper who whistles to the passing ships at dusk"


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=EXE, args=["--autoplay-policy=no-user-gesture-required"])
        pg = await b.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5)
        await pg.goto(BASE)
        await pg.fill("#idea", IDEA)
        await shot(pg, "a01-idea", "#ideaForm", "1 · Tell the Ghost what the song is about, then Start")
        await pg.click("#ideaForm button")
        await ghost_says(pg, "style")
        pid = await pg.evaluate("new URLSearchParams(location.search).get('song')")
        save_state(pid=pid)
        await shot(pg, "a02-style-choice", "#lines .line.ghost:not(.old) .acts", "2 · Let the Ghost propose styles, or set the style yourself")
        # the do-it-yourself path, shown: the style panel
        await pg.click("#tools2 button[data-panel='style']")
        await pg.wait_for_selector("#stylePanel[open]")
        await shot(pg, "a03-style-panel", "#stylePanel .grid2", "Set it yourself: 'hard' controls (tempo, key, metre, length) are obeyed; 'hints' steer")
        await pg.locator("#stylePanel [data-close]").first.click()
        # the proposals path, used
        await pg.click(await action_btn(pg, "Propose some styles"))
        await ghost_says(pg, "directions", 400)
        await shot(pg, "a04-style-options", "#lines .line.ghost:not(.old)", "3 · Pick one of the Ghost's style briefs (or Edit in panel)")
        await pg.click(await action_btn(pg, "Pick A"))
        await ghost_says(pg, "band|suggest", 300)
        await shot(pg, "a05-ensemble", "#lines .line.ghost:not(.old) .acts", "4 · Accept the suggested band, or pick instruments yourself")
        await pg.click("#tools2 button[data-panel='instruments']")
        await pg.wait_for_selector("#instrumentsPanel[open]")
        await shot(pg, "a06-instruments", "#ensembles", "Instrument picker: start from an ensemble, toggle groups, exclude ('no drums')")
        await pg.locator("#instrumentsPanel [data-close]").first.click()
        await pg.click(await action_btn(pg, "Sounds good"))
        await ghost_says(pg, "words", 120)
        await shot(pg, "a07-lyrics-choice", "#lines .line.ghost:not(.old) .acts", "5 · Lyrics: write your own, let the Ghost write them, or instrumental")
        await pg.click(await action_btn(pg, "You write them"))
        await ghost_says(pg, "draft", 300)
        await pg.wait_for_selector("#lyricsPanel[open]")
        await shot(pg, "a08-lyrics-draft", "#lyricsText", "The Ghost's draft opens in the editor: change anything")
        await pg.locator("#lyricsPanel [data-close]").first.click()
        await shot(pg, "a09-lyrics-approve", "#lines .line.ghost:not(.old) .acts", "Approve, or ask for a change ('make the chorus catchier')")
        # a short demo song: 40 seconds
        v = await api(pg, f"/api/projects/{pid}")
        style = dict(v["brief"]["style"]); style["duration"] = 40
        await api(pg, f"/api/projects/{pid}/brief", {"style": style})
        await pg.click(await action_btn(pg, "Approve"))
        await ghost_says(pg, "brief", 60)
        await shot(pg, "a10-ready", "#lines .line.ghost:not(.old) .acts", "6 · Make the first round of takes (a few versions, each a little different)")
        await pg.click(await action_btn(pg, "Make 3 takes"))
        await ghost_says(pg, "On it", 120)
        await pg.wait_for_function("document.querySelector('#now').textContent.includes('streaming')", timeout=900_000)
        await pg.wait_for_timeout(3000)
        await shot(pg, "a11-streaming", "#player", "The first take plays while it is still being made")
        v, _ = await wait_nodes(pg, pid, lambda v: [n for n in v["nodes"].values() if n["parent"] and n["status"] == "done"], 1800)
        first = sorted((n for n in v["nodes"].values() if n["parent"]), key=lambda n: n["letter"])[0]
        await pg.wait_for_timeout(2000)
        await shot(pg, "a12-takes", f".node[data-node='{first['id']}']", "7 · Each take is a node: play it, then Pick the one you like")
        # wait for the whole round, then pick A
        await wait_nodes(pg, pid, lambda v: all(n["status"] in ("done", "failed") for n in v["nodes"].values() if n["parent"]), 1800)
        await pg.locator(f".node[data-node='{first['id']}'] button[data-pick]").click()
        await ghost_says(pg, "where we could go|next", 300)
        await pg.wait_for_timeout(1500)
        await shot(pg, "a13-picked", "#lines .line.ghost:not(.old)", "Picked: the Ghost moves onto it and proposes where to go next")
        save_state(pid=pid, take_a=first["id"])
        await b.close()

if __name__ == "__main__":
    asyncio.run(main())
