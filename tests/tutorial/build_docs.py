"""Builds docs/tutorial/index.html and docs/tutorial/TUTORIAL.md from the chapters below and the screenshots in
docs/tutorial/media (PNG from the capture scripts, turned into phone-friendly JPEG here). Steps whose screenshot is
missing are left out of the page, so nothing is shown that was not captured from the running app."""
import html, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "tutorial"
MEDIA = DOC / "media"

CHAPTERS = [
    ("start", "Make a song from the start", "Boo, the Ghost, guides you: you choose how much to decide yourself.", [
        ("a01-idea", "Tell the Ghost what the song is about", "Type an idea on the start page (or hold <b>Talk</b> and say it) and press <b>Start</b>. A song is a tree of takes; the idea is its root."),
        ("a02-style-choice", "Style: proposals or your own", "The Ghost asks first. <b>Propose some styles</b> gets two to four contrasting briefs; <b>I'll set the style</b> opens the style panel."),
        ("a03-style-panel", "The style panel", "Genre, mood, groove, energy, vocal and language are <i>hints</i> (said in ACE Music's description). Tempo, key, time signature and length are <i>hard</i> controls written into ACE Music's plan."),
        ("a04-style-options", "Pick a proposed style", "Each card is a full brief (genre, mood, tempo, key, length, instruments). <b>Pick</b> it, or <b>Edit in panel</b> first."),
        ("a05-ensemble", "The band", "The Ghost suggests an ensemble from the style. Accept it, pick yourself, or let ACE choose."),
        ("a06-instruments", "The instrument picker", "Start from an ensemble (rock band, string quartet, jazz trio, …), toggle groups and single instruments, or exclude a group (no drums). Instruments are hints."),
        ("a07-lyrics-choice", "Lyrics: yours, the Ghost's, or none", "Write your own (the Ghost reviews them and changes nothing without your OK), let the Ghost write original lyrics, or go instrumental."),
        ("a08-lyrics-draft", "The lyrics editor", "Sections are tagged like <code>[Verse 1]</code> and <code>[Chorus - Full Band]</code>; the note after the dash shapes the arrangement."),
        ("a09-lyrics-approve", "Approve or revise", "<b>Approve</b>, or ask for a change in words: \"make the chorus catchier\", \"translate it to Spanish\"."),
        ("a10-ready", "Make the first takes", "The Ghost sums up the brief. <b>Make 3 takes</b> renders three versions, each a little different (a fresh performance, a tempo, a band). <b>Fast takes</b> skip writing a score first."),
        ("a11-streaming", "Listen while it is made", "The first take streams as soon as its music starts; the others wait their turn on the GPU."),
        ("a12-takes", "The takes in the tree", "Every take is a node with play, Pick, A/B, a star and Hide. Click a node for its full detail."),
        ("a13-picked", "Pick a take", "<b>Pick</b> moves the Ghost onto it. It then proposes where to go next."),
    ]),
    ("tree", "Walk the song tree: branch, compare, edit, finish", "Any take can be branched, and any earlier take walked back to.", [
        ("b01-directions", "Next round", "<b>Make all of these</b> renders the Ghost's directions as the next round, or <b>Make just this</b> one."),
        ("b02-branch-style", "Same song, another style", "In the style panel, <b>Branch: same song, this style</b> keeps the melody and chords (the take's own score) and changes the style."),
        ("b03-branch-instruments", "Same song, other instruments", "In the instrument picker, <b>Branch: same song, these instruments</b>. The change is also written into the lyrics' section notes, which ACE Music follows more closely than its description."),
        ("b04-take-panel", "The take panel", "Click a take: its status, ACE Music's plan, style, lyrics and score, with everything you can do with it."),
        ("b05-waveform", "Waveform, point and region", "Tap the waveform to set a point; drag to pick a region."),
        ("b06-redo", "Redo from a point", "<b>Redo from 0:15 (keep the start)</b>: ACE Music keeps everything before the point and writes the rest again."),
        ("b07-region", "Save a region", "<b>Save the region as video</b> or <b>Region as MP3</b>, with a short fade in and out."),
        ("b08-finish", "Loudness and finishing", "The take's EBU R128 loudness (LUFS, true peak, range) and a finishing preset for downloads: As made, Streaming (-14 LUFS), Loud (-9), Warm, Bright."),
        ("b09-score", "Edit the score", "The score ABC Music wrote, drawn as notes. Edit it and <b>Branch with this score</b>; <b>Score as MIDI</b> downloads it."),
        ("b10-extend", "Extend a take, use it as a sound reference", "<b>Extend this take +60 s</b> continues it past its end. <b>Use as sound reference</b> puts its loudest 40 seconds into ACE Music's Reference slot for the next takes (a hint)."),
        ("b11-redo-done", "Branches in the tree", "Redone and extended takes join the tree as branches; nothing is lost."),
        ("b12-compare", "Compare up to four takes", "<b>Compare</b> plays up to four takes in sync. Keys <b>1–4</b> switch at the same moment, Space plays. Star the best and <b>keep the starred, hide the others</b> (hidden, never deleted)."),
        ("b13-go-back", "Go back and branch again", "<b>Go here</b> on any picked take (or <b>Go back</b> on the brief) to branch from there. The roads not taken stay, dimmed."),
        ("b14-name", "Name the song", "<b>Name it</b> offers the song's hook (the line that comes back most) and the Ghost's title ideas."),
        ("b15-download", "Download", "<b>Save video</b> is the main download: the song over its cover as an MP4 under 5 MB that a phone's Photos and X take. 9:16 for stories, a short clip, or audio only (MP3)."),
        ("b16-upload-midi", "Upload a MIDI file", "<b>Upload audio / MIDI</b> (or drop a file). A MIDI file becomes a score: ACE Music follows its melody and chords in your style."),
        ("b17-upload-audio", "Upload a recording", "A recording (or a video's sound) can be <b>covered</b> (SheetSage2 writes down its melody and chords), <b>continued</b> (ACE Music carries on from its end), used as a <b>sound reference</b>, or set the tempo, key and length."),
        ("b18-continued", "A continued recording", "The recording plays as it was, then ACE Music's continuation. The way in is a community model, so the join can be heard."),
    ]),
    ("covers", "Cover images", "Ming-Image draws covers for a take, and pictures without a song.", [
        ("c01-propose", "Propose covers", "In a take's panel, <b>Propose covers</b>: the Ghost writes concepts from the song (title text, image, palette, lettering)."),
        ("c02-drawn", "Ming draws them", "<b>Render proposed</b>. ACE Music pauses while Ming-Image loads (about 8 minutes from disk), then draws each cover in about 25 s and ACE starts again by itself. The panel says what it is doing (loading, drawing, starting ACE Music again)."),
        ("c03-covers", "Pick a cover", "<b>Use this cover</b>: it goes into the video and MP3 downloads. Tap a cover for full size."),
        ("c03b-cover-node", "The cover on the take", "The chosen cover shows on the take in the tree."),
        ("c04-images-tab", "The Images tab", "Every picture and cover in one gallery. Tap one for full size, its prompt, Download, and <b>Use as cover</b> on any take."),
        ("c05-image-form", "Pictures without a song", "Describe a picture, pick a shape and how many, and <b>Draw</b>. Text in quotes is drawn as written."),
        ("c06-image-detail", "Use any picture as a cover", "Pick a song and a take and <b>Use as cover</b>."),
    ]),
    ("video", "Music videos", "The Ghost writes storyboards; MiniMax H3 clips are rendered by the Imagination Studio's queue and cut to the song.", [
        ("d01-storyboards", "Propose storyboards", "In a take's panel, <b>Propose storyboards</b>: two different concepts, each a list of shots that covers the song."),
        ("d02-rendering", "Render one", "<b>Render this one</b>. Each shot becomes an H3 clip through the Imagination Studio's queue (its memory guard and cooling gaps), about two minutes per clip here."),
        ("d03-done", "The finished video", "The clips are cut to the song, with the song as the sound, under 5 MB. <b>Save music video</b>."),
    ]),
    ("live", "Live play", "Magenta RealTime 2 makes music as it plays, steered by the notes you hold.", [
        ("e01-live-tab", "The Live tab", "Style, temperature, how closely it follows your notes and the style, drums on or off."),
        ("e02-playing", "Play", "<b>Start</b> (the engine is ready in about 15 s), then play the on-screen keys (several fingers at once), your computer keys A–K, or a MIDI keyboard. <b>Record</b>, then <b>Save recording</b> into the open song or the Magenta tab."),
        ("e03-ipad", "On an iPad", "Safari has no Web MIDI, so a MIDI keyboard can't reach the page there; the Live tab says so. Use the on-screen keys, a Web MIDI browser app, or Chrome on a computer."),
    ]),
    ("magenta", "Magenta jams", "Longer pieces from Magenta RealTime 2, without a song.", [
        ("f01-magenta", "Jam", "A style, a length and drums (auto, on, off), then <b>Jam</b>: about three times faster than real time once loaded."),
        ("f02-jams", "Play, download, send to a song", "Each jam has a player, <b>Download</b>, and <b>Send to song</b> (it becomes a take of that song)."),
    ]),
    ("voice", "Talk to the Ghost", "Everything above can also be said.", [
        ("g01-talk", "Hold Talk", "Hold <b>Talk</b>, speak, let go: Whisper hears you and the Ghost answers (with its voice when <b>Voice on</b>). Over the https address the microphone works on a phone too."),
    ]),
]

CSS = """:root{--bg:#06070c;--card:#10111c;--ink:#e9e6f5;--dim:#8b88a3;--line:#24223a;--violet:#9b7bff;--cyan:#5cf0ff;--gold:#ffd27a}
@media (prefers-color-scheme: light){:root:not([data-theme=dark]){--bg:#f6f4fb;--card:#fff;--ink:#1b1035;--dim:#5b5872;--line:#ddd8ee;--violet:#6a48e8;--cyan:#0a7f8f;--gold:#9a6a00}}
:root[data-theme=light]{--bg:#f6f4fb;--card:#fff;--ink:#1b1035;--dim:#5b5872;--line:#ddd8ee;--violet:#6a48e8;--cyan:#0a7f8f;--gold:#9a6a00}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,sans-serif}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 16px;display:flex;gap:12px;align-items:center;z-index:5}
header h1{font:500 19px Georgia,serif;margin:0;flex:1}header h1 b{color:var(--violet);font-weight:600}
header a,header button{color:var(--cyan);font-size:14px;background:none;border:1px solid var(--line);border-radius:999px;padding:4px 10px;text-decoration:none;cursor:pointer}
main{max-width:980px;margin:0 auto;padding:16px}nav.toc{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 18px}
nav.toc a{color:var(--ink);text-decoration:none;border:1px solid var(--line);border-radius:999px;padding:5px 12px;font-size:14px;background:var(--card)}
section.ch{margin:30px 0}section.ch>h2{font:500 26px Georgia,serif;margin:0 0 4px}section.ch>p{color:var(--dim);margin:0 0 14px}
.step{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px;margin:12px 0;display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:14px;align-items:start}
.step img{width:100%;border-radius:10px;border:1px solid var(--line);display:block;cursor:zoom-in}.step h3{margin:0 0 6px;font-size:17px}
.step .n{display:inline-block;min-width:28px;height:28px;border-radius:999px;background:var(--violet);color:#fff;text-align:center;line-height:28px;font-weight:700;margin-right:6px;font-size:14px}
.video{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px}.video video{width:100%;border-radius:10px}
.note{color:var(--dim);font-size:14px}footer{color:var(--dim);font-size:13px;text-align:center;padding:30px 16px}
@media (max-width:760px){.step{grid-template-columns:1fr}header h1{font-size:16px}}"""


def jpeg(name: str) -> Path | None:
    src = MEDIA / f"{name}.png"
    out = MEDIA / f"{name}.jpg"
    if not src.is_file():
        return out if out.is_file() else None
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vf", "scale='min(1600,iw)':-2", "-q:v", "4", str(out)], check=True)
    src.unlink()
    return out


def build(video: str | None) -> None:
    md = ["# Ghost Music Studio: a picture tutorial", "",
          "Every picture is a screenshot of the running app; the gold box marks the control being described.", ""]
    body, toc, missing = [], [], []
    for cid, title, intro, steps in CHAPTERS:
        rows, n = [], 0
        for name, head, text in steps:
            img = jpeg(name)
            if img is None:
                missing.append(name)
                continue
            n += 1
            rows.append(f'<div class="step"><a href="media/{img.name}" target="_blank"><img loading="lazy" src="media/{img.name}" alt="{html.escape(head)}"></a>'
                        f'<div><h3><span class="n">{n}</span>{head}</h3><p>{text}</p></div></div>')
        if not rows:
            continue
        toc.append(f'<a href="#{cid}">{title}</a>')
        body.append(f'<section class="ch" id="{cid}"><h2>{title}</h2><p>{intro}</p>{"".join(rows)}</section>')
    md = ["# Ghost Music Studio: a picture tutorial", "",
          "Every picture is a screenshot of the running app; the gold box marks the control being described.", ""]
    if video:
        md += [f"A video walkthrough of the same steps plays at the top of the page in the app (`/tutorial`); the MP4 is made locally by `tests/tutorial/record_video.py` and kept out of git.", ""]
    for cid, title, intro, steps in CHAPTERS:
        lines, n = [], 0
        for name, head, text in steps:
            img = MEDIA / f"{name}.jpg"
            if not img.is_file():
                continue
            n += 1
            plain = text.replace("<b>", "**").replace("</b>", "**").replace("<i>", "_").replace("</i>", "_").replace("<code>", "`").replace("</code>", "`")
            lines += [f"{n}. **{head}** — {plain}", "", f"   ![{head}](media/{img.name})", ""]
        if lines:
            md += [f"## {title}", "", intro, ""] + lines
    (DOC / "TUTORIAL.md").write_text("\n".join(md) + "\n")
    vid = (f'<div class="video"><h2 style="font:500 22px Georgia,serif;margin:0 0 8px">Video walkthrough</h2>'
           f'<video controls playsinline preload="metadata"><source src="{html.escape(video)}" type="video/mp4" '
           f'onerror="this.closest(\'.video\').remove()"></video></div>') if video else ""
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ghost Music Studio tutorial</title><style>{CSS}</style></head><body>
<header><h1>Ghost <b>Music</b> Studio · tutorial</h1><a href="/">Open the app</a><button type="button" onclick="const r=document.documentElement;r.dataset.theme=(r.dataset.theme==='light'||(!r.dataset.theme&&matchMedia('(prefers-color-scheme: light)').matches))?'dark':'light'">Theme</button></header>
<main><p class="note">Every picture is a screenshot of the running app; the gold box marks the control being described. Songs are made with
<a href="https://acemusic.ai" target="_blank" rel="noopener">ACE Music</a>.</p><nav class="toc">{''.join(toc)}</nav>{vid}{''.join(body)}</main>
<footer>Ghost Music Studio · made with ACE Music, Ming-Image, Magenta RealTime, MiniMax H3 (via the Imagination Studio) and the Ghost from Ghost Machine Studio. Full credits in the app.</footer>
</body></html>"""
    (DOC / "index.html").write_text(page)
    print("built", DOC / "index.html", "| missing screenshots:", missing)


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else None)
