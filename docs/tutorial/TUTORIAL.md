# Ghost Music Studio: a picture tutorial

Every picture is a screenshot of the running app; the gold box marks the control being described.

A video walkthrough of the same steps plays at the top of the page in the app (`/tutorial`); the MP4 is made locally by `tests/tutorial/record_video.py` and kept out of git.

## Make a song from the start

Boo, the Ghost, guides you: you choose how much to decide yourself.

1. **Tell the Ghost what the song is about** — Type an idea on the start page (or hold **Talk** and say it) and press **Start**. A song is a tree of takes; the idea is its root.

   ![Tell the Ghost what the song is about](media/a01-idea.jpg)

2. **Style: proposals or your own** — The Ghost asks first. **Propose some styles** gets two to four contrasting briefs; **I'll set the style** opens the style panel.

   ![Style: proposals or your own](media/a02-style-choice.jpg)

3. **The style panel** — Genre, mood, groove, energy, vocal and language are _hints_ (said in ACE Music's description). Tempo, key, time signature and length are _hard_ controls written into ACE Music's plan.

   ![The style panel](media/a03-style-panel.jpg)

4. **Pick a proposed style** — Each card is a full brief (genre, mood, tempo, key, length, instruments). **Pick** it, or **Edit in panel** first.

   ![Pick a proposed style](media/a04-style-options.jpg)

5. **The band** — The Ghost suggests an ensemble from the style. Accept it, pick yourself, or let ACE choose.

   ![The band](media/a05-ensemble.jpg)

6. **The instrument picker** — Start from an ensemble (rock band, string quartet, jazz trio, …), toggle groups and single instruments, or exclude a group (no drums). Instruments are hints.

   ![The instrument picker](media/a06-instruments.jpg)

7. **Lyrics: yours, the Ghost's, or none** — Write your own (the Ghost reviews them and changes nothing without your OK), let the Ghost write original lyrics, or go instrumental.

   ![Lyrics: yours, the Ghost's, or none](media/a07-lyrics-choice.jpg)

8. **The lyrics editor** — Sections are tagged like `[Verse 1]` and `[Chorus - Full Band]`; the note after the dash shapes the arrangement.

   ![The lyrics editor](media/a08-lyrics-draft.jpg)

9. **Approve or revise** — **Approve**, or ask for a change in words: "make the chorus catchier", "translate it to Spanish".

   ![Approve or revise](media/a09-lyrics-approve.jpg)

10. **Make the first takes** — The Ghost sums up the brief. **Make 3 takes** renders three versions, each a little different (a fresh performance, a tempo, a band). **Fast takes** skip writing a score first.

   ![Make the first takes](media/a10-ready.jpg)

11. **Listen while it is made** — The first take streams as soon as its music starts; the others wait their turn on the GPU.

   ![Listen while it is made](media/a11-streaming.jpg)

12. **The takes in the tree** — Every take is a node with play, Pick, A/B, a star and Hide. Click a node for its full detail.

   ![The takes in the tree](media/a12-takes.jpg)

13. **Pick a take** — **Pick** moves the Ghost onto it. It then proposes where to go next.

   ![Pick a take](media/a13-picked.jpg)

## Walk the song tree: branch, compare, edit, finish

Any take can be branched, and any earlier take walked back to.

1. **Next round** — **Make all of these** renders the Ghost's directions as the next round, or **Make just this** one.

   ![Next round](media/b01-directions.jpg)

2. **Same song, another style** — In the style panel, **Branch: same song, this style** keeps the melody and chords (the take's own score) and changes the style.

   ![Same song, another style](media/b02-branch-style.jpg)

3. **Same song, other instruments** — In the instrument picker, **Branch: same song, these instruments**. The change is also written into the lyrics' section notes, which ACE Music follows more closely than its description.

   ![Same song, other instruments](media/b03-branch-instruments.jpg)

4. **The take panel** — Click a take: its status, ACE Music's plan, style, lyrics and score, with everything you can do with it.

   ![The take panel](media/b04-take-panel.jpg)

5. **Waveform, point and region** — Tap the waveform to set a point; drag to pick a region.

   ![Waveform, point and region](media/b05-waveform.jpg)

6. **Redo from a point** — **Redo from 0:15 (keep the start)**: ACE Music keeps everything before the point and writes the rest again.

   ![Redo from a point](media/b06-redo.jpg)

7. **Save a region** — **Save the region as video** or **Region as MP3**, with a short fade in and out.

   ![Save a region](media/b07-region.jpg)

8. **Loudness and finishing** — The take's EBU R128 loudness (LUFS, true peak, range) and a finishing preset for downloads: As made, Streaming (-14 LUFS), Loud (-9), Warm, Bright.

   ![Loudness and finishing](media/b08-finish.jpg)

9. **Edit the score** — The score ABC Music wrote, drawn as notes. Edit it and **Branch with this score**; **Score as MIDI** downloads it.

   ![Edit the score](media/b09-score.jpg)

10. **Extend a take, use it as a sound reference** — **Extend this take +60 s** continues it past its end. **Use as sound reference** puts its loudest 40 seconds into ACE Music's Reference slot for the next takes (a hint).

   ![Extend a take, use it as a sound reference](media/b10-extend.jpg)

11. **Branches in the tree** — Redone and extended takes join the tree as branches; nothing is lost.

   ![Branches in the tree](media/b11-redo-done.jpg)

12. **Compare up to four takes** — **Compare** plays up to four takes in sync. Keys **1–4** switch at the same moment, Space plays. Star the best and **keep the starred, hide the others** (hidden, never deleted).

   ![Compare up to four takes](media/b12-compare.jpg)

13. **Go back and branch again** — **Go here** on any picked take (or **Go back** on the brief) to branch from there. The roads not taken stay, dimmed.

   ![Go back and branch again](media/b13-go-back.jpg)

14. **Name the song** — **Name it** offers the song's hook (the line that comes back most) and the Ghost's title ideas.

   ![Name the song](media/b14-name.jpg)

15. **Download** — **Save video** is the main download: the song over its cover as an MP4 under 5 MB that a phone's Photos and X take. 9:16 for stories, a short clip, or audio only (MP3).

   ![Download](media/b15-download.jpg)

16. **Upload a MIDI file** — **Upload audio / MIDI** (or drop a file). A MIDI file becomes a score: ACE Music follows its melody and chords in your style.

   ![Upload a MIDI file](media/b16-upload-midi.jpg)

17. **Upload a recording** — A recording (or a video's sound) can be **covered** (SheetSage2 writes down its melody and chords), **continued** (ACE Music carries on from its end), used as a **sound reference**, or set the tempo, key and length.

   ![Upload a recording](media/b17-upload-audio.jpg)

18. **A continued recording** — The recording plays as it was, then ACE Music's continuation. The way in is a community model, so the join can be heard.

   ![A continued recording](media/b18-continued.jpg)

## Cover images

Ming-Image draws covers for a take, and pictures without a song.

1. **Propose covers** — In a take's panel, **Propose covers**: the Ghost writes concepts from the song (title text, image, palette, lettering).

   ![Propose covers](media/c01-propose.jpg)

2. **Ming draws them** — **Render proposed**. ACE Music pauses while Ming-Image loads (about 8 minutes from disk), then draws each cover in about 25 s and ACE starts again by itself. The panel says what it is doing (loading, drawing, starting ACE Music again).

   ![Ming draws them](media/c02-drawn.jpg)

3. **Pick a cover** — **Use this cover**: it goes into the video and MP3 downloads. Tap a cover for full size.

   ![Pick a cover](media/c03-covers.jpg)

4. **The cover on the take** — The chosen cover shows on the take in the tree.

   ![The cover on the take](media/c03b-cover-node.jpg)

5. **The Images tab** — Every picture and cover in one gallery. Tap one for full size, its prompt, Download, and **Use as cover** on any take.

   ![The Images tab](media/c04-images-tab.jpg)

6. **Pictures without a song** — Describe a picture, pick a shape and how many, and **Draw**. Text in quotes is drawn as written.

   ![Pictures without a song](media/c05-image-form.jpg)

7. **Use any picture as a cover** — Pick a song and a take and **Use as cover**.

   ![Use any picture as a cover](media/c06-image-detail.jpg)

## Music videos

The Ghost writes storyboards; MiniMax H3 clips are rendered by the Imagination Studio's queue and cut to the song.

1. **Propose storyboards** — In a take's panel, **Propose storyboards**: two different concepts, each a list of shots that covers the song.

   ![Propose storyboards](media/d01-storyboards.jpg)

2. **Render one** — **Render this one**. Each shot becomes an H3 clip through the Imagination Studio's queue (its memory guard and cooling gaps), about two minutes per clip here.

   ![Render one](media/d02-rendering.jpg)

3. **The finished video** — The clips are cut to the song, with the song as the sound, under 5 MB. **Save music video**.

   ![The finished video](media/d03-done.jpg)

## Live play

Magenta RealTime 2 makes music as it plays, steered by the notes you hold.

1. **The Live tab** — Style, temperature, how closely it follows your notes and the style, drums on or off.

   ![The Live tab](media/e01-live-tab.jpg)

2. **Play** — **Start** (the engine is ready in about 15 s), then play the on-screen keys (several fingers at once), your computer keys A–K, or a MIDI keyboard. **Record**, then **Save recording** into the open song or the Magenta tab.

   ![Play](media/e02-playing.jpg)

3. **On an iPad** — Safari has no Web MIDI, so a MIDI keyboard can't reach the page there; the Live tab says so. Use the on-screen keys, a Web MIDI browser app, or Chrome on a computer.

   ![On an iPad](media/e03-ipad.jpg)

## Magenta jams

Longer pieces from Magenta RealTime 2, without a song.

1. **Jam** — A style, a length and drums (auto, on, off), then **Jam**: about three times faster than real time once loaded.

   ![Jam](media/f01-magenta.jpg)

2. **Play, download, send to a song** — Each jam has a player, **Download**, and **Send to song** (it becomes a take of that song).

   ![Play, download, send to a song](media/f02-jams.jpg)

## Talk to the Ghost

Everything above can also be said.

1. **Hold Talk** — Hold **Talk**, speak, let go: Whisper hears you and the Ghost answers (with its voice when **Voice on**). Over the https address the microphone works on a phone too.

   ![Hold Talk](media/g01-talk.jpg)

