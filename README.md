# Ghost Music Studio

**Songs made with [ACE Music](https://acemusic.ai)** (ACE Music V1 Flash), guided by the Ghost.

A separate Ghost-branded app in the multiverse format of Ghost Machine Studio: you tell the Ghost (Boo) what the song is
about; it asks whether you want to set the style yourself or have it propose some, suggests an ensemble, asks whether
you write the lyrics, it writes them, or the song is instrumental; then it makes a round of takes with ACE Music and you
walk the song as a tree of choices: pick a take, branch (same song in another style, other instruments, edited lyrics,
an edited score, a new ending), go back to any earlier take, compare two takes A/B. Every take keeps its full state
(style, instruments, lyrics, score, seed, what was sent to ACE Music), so any take can be made again or remixed.

## What else it does

- **Downloads**: the main download of a take is a video: the whole song over its cover (or a Ghost title card), MP4
  H.264 High@4.1 yuv420p, constant 24 fps, SAR 1:1, AAC-LC, +faststart (Photos- and X-safe), 1080x1080 or 1080x1920,
  always under 5 MB. Audio-only MP3 (under 5 MB, bitrate from length) is a secondary link; the FLAC master stays local.
- **Cover art** with Ming-Image-0.2-Design: the Ghost proposes concepts, a batch renders in one model load.
- **Covers of recordings**: SheetSage2 (installed into ACE Music's service) transcribes an upload into the score a
  cover follows; MIDI uploads become that score directly.
- **Images tab** (Ming): a gallery of every cover and picture made, and text-to-image without a song; any picture can
  become a take's cover.
- **Magenta tab**: Magenta RealTime 2 jams without a song (style, 15 s to 2 min, drums), kept with a player, download
  and "send to a song".
- **Live tab**: Magenta RealTime 2 played live in 200 ms steps, steered by held notes (Web MIDI keyboards, multi-touch
  on-screen keys, computer keys), a style and a drums switch; record and save as a take. Safari (and so every iPad
  browser) has no Web MIDI: the tab says so and the on-screen keys work there.
- **One heavy job at a time**: Ming batches and Magenta check memory first, release the brain, and pause ACE Music
  when they need its room (it comes back by itself); a memory guard stops the app's model processes before the machine
  runs out.
- **Music videos**: the Ghost writes storyboards, MiniMax H3 clips are rendered by the Imagination Studio's queue and
  cut to the song (under 5 MB).
- **Real audio into ACE Music**: a recording can be **continued** (it is read into ACE Music's own tokens and latent
  with HoppouAI's community tokenizer and encoder, then ACE's retake carries on from its end; the join can be audible) or
  be a **sound reference** (its loudest 40 s go into the Reference slot of Flash's prompt; a hint).
- **The Ghost listens**: "Describe it" on an uploaded recording runs a music captioner (ACE-Step Captioner) that
  describes it; the brain turns that into the brief: style fields, instruments, a caption in ACE Music's words (the style
  panel's description) and a note per lyric section, all editable, and it works beside the sound reference. Same seed,
  four instrumental uploads: ACE's plans named the upload's genre 0/4 times with only its tempo and key, 4/4 with the
  listening brief (instruments 12 % -> 83 %; with the sound reference too, 92 %). ACE Music still makes all the music.
- **Editing and finishing**: a waveform with a point and a region (redo from the point, save the region as video or MP3),
  EBU R128 loudness, finishing presets (streaming -14 LUFS, loud -9, warm, bright), compare up to four takes with keys
  1–4, name a song by its hook, notes as MIDI.
- **Voice**: hold Talk (Whisper hears you, Kokoro answers) over https; over plain http Talk records a voice memo.

## What runs where

| Part | What | Notes |
| --- | --- | --- |
| Songs | ACE Music V1 Flash: `acemusic` service built from source, vLLM language model with the DSpark music drafter, PyTorch DiT + decoder | `scripts/ace.sh start` |
| The Ghost's brain | NVIDIA Nemotron 3.5 Bolt as the local Imagination Studio runs it (loaded through the Studio's own API) | `GMS_BRAIN_URL` for another OpenAI-compatible server, `GMS_BRAIN=off` for built-in lines |
| The Ghost's voice | Kokoro-82M (speech) + Whisper small via faster-whisper (hearing), `voice/server.py` | optional; text chat without it |
| Cover art | Ming-Image-0.2-Design (`workers/ming_worker.py`, `.venv-ming`) | `GMS_MING_MODEL`; a batch pauses ACE Music |
| Live / jams | Magenta RealTime 2 through JAX (`workers/mrt_live.py`, `.venv-mrt`) | `GMS_MRT_HOME`; ~20 GB with a fixed JAX pool, one at a time |
| Music videos | MiniMax H3 via the Imagination Studio's queue | the Studio decides memory and cooling |
| Listening | ACE-Step Captioner (`workers/listen_worker.py`, `.venv-listen`: a 3 MB overlay on ACE's own venv) | `GMS_LISTEN_MODELS`; ~17 GB on the GPU for ~10 s a song, one at a time, cached per file |
| The app | FastAPI + one page (`static/`) | `serve.sh start`; one process on all addresses (`gms/run.py`) |

## Start / stop

```sh
./serve.sh start      # memory guard, ACE Music, voice, app on 127.0.0.1:8790
./serve.sh status
./serve.sh stop       # app, voice, ACE Music (./serve.sh stop all also ends the guard)
```

Install: build ACE Music from source (`uv sync --extra pytorch --extra vllm`, `cargo build --release --locked`), download
its weights (`lm/`, `dit/`, `decoder/`, `drafter/`) to `$HOME/models/ace-music-v1-flash`, prepare the vLLM drafter
(`python -m acemusic.backend.pytorch.lm_reduce_drafter <models>/drafter <models>/lm`), then `uv sync --group dev` here and
`uv venv .venv-voice && uv pip install --python .venv-voice/bin/python -r voice/requirements.txt` for the voice.

Model locations default to `~/models/...`; put this machine's own paths in a `local.env` next to `serve.sh` (not in
git), for example:

```sh
GMS_MING_MODEL="/data/models/ming-image-0.2-design"
GMS_MRT_HOME="/data/models/magenta-rt/mrt2"
GMS_EVICT_EXTRA="/data/models/ming-image-0.2-design:/data/models/magenta-rt"   # colon-separated
```

The Ghost's brain and the music videos use a local [Imagination Studio](https://github.com/drowzeys) when one runs at
`127.0.0.1:7870`; without it the Ghost uses built-in lines (or `GMS_BRAIN_URL`) and music videos are off.

## What ACE Music can and cannot do here

- **Hard controls** (written into ACE Music's plan): length, tempo, key, time signature, an ABC score to follow, the seed.
- **Hints** (said in its description and the lyrics' section notes): genre, mood, groove, energy, vocal, language,
  instruments. It usually follows them; they are not guarantees, and the page labels them so.
- **MIDI uploads** become an ABC score (melody + chord names) that ACE Music follows: a real, direct use.
- **Audio / video uploads**: their sound is extracted (FFmpeg) and measured (length, estimated tempo and key), which can
  set a take's plan, or be covered (SheetSage2 transcription, CC BY-NC weights, installed separately into ACE Music's
  service). ACE Music's own code cannot start from outside audio; with HoppouAI's community tokenizer and latent encoder
  the app gives a stopped "context" song the recording as its written music and lets ACE's retake continue it (measured:
  the kept part is bit-identical, the continuation's harmony matches the recording's end at chroma similarity 0.83 vs
  0.49 for an unrelated take; the tokenizer matches Flash's own tokens only 22.8% of the time, so the join can be heard).
- **Sound reference** (hint): a recording's loudest 40 s, as Flash music tokens, in the Reference slot of the prompt.
  Measured: the same vague caption and seed planned "explosive surf rock" without it and "nylon guitar, violin, hand
  percussion" with a fingerpicked folk take as the reference.
- **No stems** or per-instrument regeneration: ACE Music renders one stereo mix. Instrument changes work best through
  the lyrics' section notes, which the app rewrites on an instrument branch (measured: caption-only was ignored).
- **Covers of a recording** follow a SheetSage2 transcription, whose mistakes carry over.

## Tests

`pytest` (no models: tree rules, request mapping, MIDI to ABC, uploads, every shared MP3 under 5 MB); with the app
running: `tests/e2e_browser.py` (both guide paths), `tests/e2e_voice.py` (fake microphone over https),
`tests/e2e_phone_video.py` (phone-width Save video: codec, profile, 24 fps CFR, SAR, size), `tests/e2e_live.py`.

## Licences

This repository's code: MIT (see `LICENSE`). ACE Music v1 Flash is licensed under the ACE Music v1 Flash Community
License Agreement, Copyright © 2026 TimeDomain, Inc. All Rights Reserved (see `NOTICE`); its weights are not included
here. Offering this app to other people as a music-generation service needs a separate licence from TimeDomain
(Section 4.3 of that agreement) unless it is a free, non-monetised demo. SheetSage2 and MERT-v2 are CC BY-NC 4.0
(non-commercial). MiniMax H3's community licence excludes the EU, the UK, the Republic of Korea and the USA. Full credits:
`CREDITS.md`.
