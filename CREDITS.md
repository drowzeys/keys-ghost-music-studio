# Credits

Ghost Music Studio is a separate app built on the work below. The page shows the same list (Credits, `GET /api/credits`),
and the text **ACE Music** linked to [acemusic.ai](https://acemusic.ai) stays visible in its header on every screen
where music is made or played, as the ACE Music v1 Flash Community License asks.

## ACE Music V1 Flash — the song model

- **ACE Music V1 Flash** by **ACE Music / TimeDomain, Inc.** — [acemusic.ai](https://acemusic.ai). The looped language
  model, the DSpark drafter, the DiT and the audio decoder, run by its own `acemusic` service (Rust service + Python
  workers) built from [github.com/ACE-Music/ACE-Music-V1-Flash](https://github.com/ACE-Music/ACE-Music-V1-Flash).
- ACE Music v1 Flash is licensed under the ACE Music v1 Flash Community License Agreement, Copyright © 2026 TimeDomain,
  Inc. All Rights Reserved. Its code is Apache-2.0. Its Acceptable Use Policy (Exhibit A) applies to every song made
  here: no imitation of a real singer's or artist's voice, name or likeness, nothing that infringes others' rights.
- The weights are downloaded by the person running the app (`hf download ACE-Music/ACE-Music-V1-Flash`) and are
  **not** redistributed by this repository.
- ACE Music's language model is derived from **Qwen3.5-2B-Base** by the Qwen team (Apache-2.0).
- ACE Music builds on vLLM (Apache-2.0), PyTorch (BSD-3-Clause) and flash-linear-attention (MIT) here.

## Ghost Machine Studio — the format and code reused

From **Ghost Machine Studio** (keys / drowzeys, MIT), the multiverse format: a work walked as a tree of choices, the
Ghost proposing, the person picking, roads not taken kept and dimmed, any node walked back to and branched from.

- `gms/tree.py`: ported from `gma/multiverse/tree.py` (the tree rules, rounds of lettered options, choose/goto, the
  atomic per-project store), with a film clip replaced by a song take and its full state.
- `gms/service.py`: the queue-and-follow pattern of `gma/multiverse/service.py` (listeners, `changed`, `resume`),
  rewritten around ACE Music's own queue.
- `gms/agent.py`, `gms/writer.py`: the Ghost's way of guiding (`gma/multiverse/voice.py`, `writer.py`): JSON asked of
  the brain, a plain fallback when there is none, picks read in code first.
- `static/boo.js`: Boo's face, ported from `voice_agent/static/multiverse/ghost.js` (the Three.js body, moods, eyes,
  mouth, traces and loop unchanged; the WebSocket voice, face tracking and avatar left out).
- `static/style.css`: the look's tokens from `voice_agent/static/multiverse/multiverse.css`.
- `voice/server.py`: adapted from `voice_agent/kokoro_server.py` (Kokoro engine and trimming), plus Whisper.

## The Ghost's brain and voice

- **NVIDIA Nemotron 3.5 Bolt** (NVIDIA, OpenMDW License Agreement 1.1), as the local **Imagination Studio** (Keys and
  Sam Wasserman / Wasserman Productions, Apache-2.0) runs it as its managed engine (engine by MiaAI-Lab on TensorFold,
  MIT / Apache-2.0). This app only asks the Studio to load it, through the Studio's own API, and talks to it.
- On a Mac, the brain is **Qwen3.8-27B** (Macs with 96 GB or more) or **Qwen3-4B-Instruct-2507** (smaller Macs) by the
  **Qwen team, Alibaba** (Apache-2.0), in the 4-bit MLX conversions by **mlx-community**, served by **mlx-lm**
  (Apple, MIT) through its OpenAI-compatible server (`scripts/brain-mlx.sh`).
- **Kokoro-82M** by hexgrad (Apache-2.0): the Ghost's voice. misaki and spaCy (MIT) for its text.
- **faster-whisper** by SYSTRAN (MIT) with **Whisper small** by OpenAI (MIT): hearing the person.

## Cover art

- **Ming-Image-0.2-Design** by **inclusionAI** (MIT): cover art. `workers/ming_worker.py` imports the official
  checkout's `infer.py` (`load_model_and_processor`, `run_generation`) unchanged; weights are downloaded by you and not
  redistributed. Run with PyTorch, Transformers (Apache-2.0), Diffusers (Apache-2.0), Accelerate (Apache-2.0), PEFT
  (Apache-2.0).

## Live mode and jams

- **Magenta RealTime 2** (`mrt2_small`) by **Google DeepMind** (Magenta team), weights CC-BY-4.0, code Apache-2.0
  ([github.com/magenta/magenta-realtime](https://github.com/magenta/magenta-realtime)): Live mode (`workers/mrt_live.py`,
  music generated in 200 ms steps steered by the notes held, a style and a drums switch) and offline jams
  (`workers/mrt_worker.py`), through the library's JAX path on Linux and its MLX path on a Mac (`workers/mrt_backend.py`). **Magenta RealTime 3** (`mrt3_base`) was measured
  (`workers/mrt_bench.py`) and is too slow here for live audio-to-audio. Weights are downloaded by you, not shipped.

## Music videos

- **MiniMax H3** by **MiniMax** — Powered by MiniMax H3. Clips are rendered by the local Imagination Studio's queue
  (its FastH3 engine: 8 passes with sparse attention, by the FastVideo team), never by this app's own process. MiniMax H3
  is licensed under the MiniMax H3 Community License Agreement, Copyright © 2026 MiniMax. All Rights Reserved. **Its
  Applicable Territory excludes the European Union, the United Kingdom, the Republic of Korea and the United States**;
  use there needs a separate licence from MiniMax (platform.minimax.io/h3-license).
- **MiniMax-H3-NVFP4** by **NVIDIA** (NVIDIA Open Model Agreement + the MiniMax H3 licence): downloaded to the external
  disk, not used yet: it ships for TensorRT-LLM on B300/GB300, and a Diffusers development environment for it does not
  fit on the internal disk now.

## Real audio into ACE Music (sound reference, continuing a recording)

- **ACE-Step Captioner** by **ACE Studio** (the `ACE-Music` organisation on Hugging Face), MIT, a fine-tune of
  **Qwen2.5-Omni-7B** (Qwen team, Apache 2.0): the listening model. `workers/listen_worker.py` runs it to describe an
  uploaded recording; `gms/listen.py` has the Studio's brain turn that into the brief (style, instruments, ACE caption,
  section notes). It only writes words; ACE Music still makes all the music.
- Evaluated for the listening model and not used in the app: **MOSS-Music-8B-Instruct** by **OpenMOSS** (Apache 2.0)
  and **Music Flamingo** by **NVIDIA** (NVIDIA licence, non-commercial). Music Flamingo also served as the independent
  listener that judged the with/without takes in `tests/listen/judge.py` (tests only). Measurements: `tests/listen/`.
- **ACE Music v1 Flash Audio Tokenizer** and **ACE Music v1 Flash Latent Encoder** by **HoppouAI**: community Model
  Derivatives of ACE Music v1 Flash under the ACE Music v1 Flash Community License, shared for research, learning and
  personal projects (not commercial), not affiliated with ACE Music. `workers/ace_audio.py` imports their own code
  (`wannabe_tokenizer`, `flash_encode.py`) from the downloaded folders at run time; nothing of theirs is copied here.
- **WannabeTokenizer V3** by **ManyOtherFunctions** (the tokenizer's base and inference code; weights under their upstream
  licences, the YuE2 side CC BY-NC 4.0) and the **YuE2 VAE** by **m-a-p** (CC BY-NC 4.0, non-commercial).
- `patches/ace-reference-slot.patch`: a small local change to ACE Music's Apache-2.0 code so its prompt's Reference slot
  takes music tokens instead of always `none` (`scripts/apply_ace_patches.sh` applies it).

## Ideas borrowed (reimplemented, no code copied)

- **Remiqora** by Nikolay Cherkashin (inikolax), MIT: comparing up to four takes with keys 1–4 and keeping the best,
  redoing a take from a point, naming a song by its hook, notes as MIDI, the Reference slot for covers.
- **SoundBot** by Huckrick, GPL-3.0-or-later: EBU R128 loudness (LUFS, true peak, LRA) beside the waveform, region
  selection and export, finishing presets (normalise, EQ, compressor, limiter). SoundBot's code is GPL and is not used;
  these are written from scratch on FFmpeg.

## Libraries

FastAPI, Uvicorn (BSD-3-Clause), HTTPX (BSD-3-Clause), NumPy (BSD-3-Clause), mido (MIT) for MIDI uploads, FFmpeg
(LGPL-2.1+/GPL) for audio and video uploads, abcjs (MIT, loaded from cdnjs) to draw scores, Three.js (MIT, loaded from
cdnjs) for Boo, Playwright (Apache-2.0) for the end-to-end test. On a Mac: **MLX** and **mlx-lm** by Apple machine
learning research (MIT) run ACE Music's three models, Magenta RealTime and the brain; **uv** by Astral (MIT/Apache-2.0)
installs the environments; the static **FFmpeg** builds for macOS by **Martin Riedl** (ffmpeg.martin-riedl.de, GPL) are
used when no ffmpeg is installed; ACE Music's own prebuilt `acemusic` program (Apache-2.0) comes from its release.

## Covers of recordings

- **SheetSage2** and its **MERT-v2-FullSong** encoder by **m-a-p** (Multimodal Art Projection), CC BY-NC 4.0
  (non-commercial): ACE Music's service runs it to transcribe an uploaded recording into the ABC score a cover follows.
  Installed separately by the person running the app (not shipped here).
