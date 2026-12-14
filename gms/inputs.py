"""What the person brings: audio files (.mp3 .wav .flac .m4a .ogg, and the sound of an .mp4/.mov/.webm) and MIDI.

Uploads are untrusted: each goes into a folder of its own under the app's data directory, under a size limit, is
never executed, and is only read by FFmpeg (audio) or mido (MIDI) in a subprocess / pure-Python parser.

What each becomes, and what ACE Music can really do with it:
- MIDI -> an ABC score (melody line with chord names, tempo, metre and key from the file). ACE Music follows an ABC
  score given as ``score``: the melody and harmony are kept and the style is changed. This is a real, direct use.
- Audio -> 48 kHz WAV, its length, an estimated tempo and key (cheap signal estimates, labelled so). ACE Music makes a
  cover of an audio song only through a score transcribed by SheetSage2, which it does not ship (its weights are
  CC BY-NC 4.0 and gated); when SheetSage2 is set up in the ACE service (``GET /api/cover`` ready) the upload can be
  covered, otherwise the page says so. Without it, an audio upload can still set a take's length, tempo and key, and be
  played beside the takes for comparison. Continuing a recording and using it as a sound reference go through HoppouAI's
  community tokenizer and latent encoder (gms/audioin.py); ACE Music's own retake keeps
  the beginning of one of its own songs (it needs that song's music tokens).
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import numpy as np

MAX_BYTES = 80 * 1024 * 1024
MAX_SECONDS = 15 * 60
AUDIO = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus"}
VIDEO = {".mp4", ".mov", ".webm", ".mkv"}
MIDI = {".mid", ".midi"}
NAME = re.compile(r"[^A-Za-z0-9._ -]+")

PITCH_NAMES_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
PITCH_NAMES_FLAT = ["C", "D♭", "D", "E♭", "E", "F", "G♭", "G", "A♭", "A", "B♭", "B"]
# Krumhansl-Kessler key profiles
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


class InputError(ValueError):
    pass


def ffmpeg() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def safe_name(name: str) -> str:
    base = NAME.sub("_", Path(name or "upload").name)[:80].strip(" .") or "upload"
    return base


def kind_of(name: str) -> str:
    ext = Path(name).suffix.lower()
    if ext in AUDIO:
        return "audio"
    if ext in VIDEO:
        return "video"
    if ext in MIDI:
        return "midi"
    raise InputError(f"{ext or 'this file type'} is not taken: audio (.mp3 .wav .flac .m4a .ogg), video (.mp4 .mov .webm) or MIDI (.mid)")


def estimate_key(chroma: np.ndarray) -> tuple[str, float]:
    """The key whose Krumhansl-Kessler profile best matches a 12-bin pitch-class profile, and the correlation."""
    best, name = -2.0, "C major"
    for tonic in range(12):
        for profile, mode in ((MAJOR, "major"), (MINOR, "minor")):
            r = float(np.corrcoef(chroma, np.roll(profile, tonic))[0, 1])
            if r > best:
                names = PITCH_NAMES_FLAT if (mode == "major" and tonic in (1, 3, 5, 8, 10)) or (mode == "minor" and tonic in (0, 2, 3, 5, 7, 10)) else PITCH_NAMES_SHARP
                best, name = r, f"{names[tonic]} {mode}"
    return name, best


def analyse_audio(wav: Path) -> dict:
    """Length, a tempo estimate (onset autocorrelation) and a key estimate (chroma vs key profiles), from 22.05 kHz mono."""
    raw = subprocess.run([ffmpeg(), "-v", "error", "-i", str(wav), "-ac", "1", "-ar", "22050", "-f", "f32le", "-"],
                         capture_output=True, timeout=300).stdout
    x = np.frombuffer(raw, dtype=np.float32)
    sr = 22050
    seconds = len(x) / sr
    out = {"seconds": round(seconds, 2)}
    if seconds < 3:
        return out
    n, hop = 4096, 1024
    frames = 1 + (len(x) - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(frames)[:, None]
    win = np.hanning(n).astype(np.float32)
    mag = np.abs(np.fft.rfft(x[idx] * win, axis=1))
    freqs = np.fft.rfftfreq(n, 1 / sr)
    # tempo: spectral flux onset envelope, autocorrelation between 60 and 200 BPM, weighted toward 120
    flux = np.maximum(0, np.diff(np.log1p(mag), axis=0)).sum(axis=1)
    flux = flux - flux.mean()
    ac = np.correlate(flux, flux, mode="full")[len(flux) - 1:]
    fps = sr / hop
    lags = np.arange(len(ac))
    bpm = np.where(lags > 0, 60 * fps / np.maximum(lags, 1), 0)
    ok = (bpm >= 60) & (bpm <= 200)
    weight = np.exp(-0.5 * (np.log2(np.maximum(bpm, 1) / 120) / 0.9) ** 2)
    score = np.where(ok, ac * weight, -np.inf)
    lag = int(np.argmax(score))
    if lag > 0:
        out["bpm_estimate"] = round(float(60 * fps / lag))
    # key: chroma from 55 Hz to 2 kHz
    band = (freqs >= 55) & (freqs <= 2000)
    midi = 69 + 12 * np.log2(freqs[band] / 440.0)
    pcs = np.mod(np.round(midi), 12).astype(int)
    energy = (mag[:, band] ** 2).sum(axis=0)
    chroma = np.bincount(pcs, weights=energy, minlength=12)
    if chroma.sum() > 0:
        key, r = estimate_key(chroma / chroma.sum())
        out["key_estimate"] = key
        out["key_confidence"] = round(r, 2)
    out["loudness_rms_db"] = round(20 * math.log10(float(np.sqrt(np.mean(x ** 2))) + 1e-9), 1)
    return out


# ---------------------------------------------------------------- MIDI -> ABC

def abc_pitch(midi_note: int, spelled: tuple[int, int]) -> str:
    """ABC for a note spelled as (letter index 0-6 from C, accidental -1/0/1); C4 = MIDI 60 = "C", C5 = "c"."""
    letter_idx, acc = spelled
    octave = (midi_note - acc) // 12 - 1
    ch = "CDEFGAB"[letter_idx]
    if octave >= 5:
        return ch.lower() + "'" * (octave - 5)
    return ch + "," * (4 - octave)


SHARP_SPELL = [(0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (3, 0), (3, 1), (4, 0), (4, 1), (5, 0), (5, 1), (6, 0)]
FLAT_SPELL = [(0, 0), (1, -1), (1, 0), (2, -1), (2, 0), (3, 0), (4, -1), (4, 0), (5, -1), (5, 0), (6, -1), (6, 0)]
KEY_SIGS = {  # key name -> number of sharps (+) or flats (-)
    "C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "F": -1, "Bb": -2, "Eb": -3, "Ab": -4, "Db": -5, "Gb": -6,
    "Am": 0, "Em": 1, "Bm": 2, "F#m": 3, "C#m": 4, "G#m": 5, "D#m": 6, "Dm": -1, "Gm": -2, "Cm": -3, "Fm": -4, "Bbm": -5, "Ebm": -6,
}
SHARP_ORDER = [3, 0, 4, 1, 5, 2, 6]  # F C G D A E B as letter indexes
FLAT_ORDER = [6, 2, 5, 1, 4, 0, 3]  # B E A D G C F


def key_signature(key: str) -> dict[int, int]:
    n = KEY_SIGS.get(key, 0)
    if n >= 0:
        return {letter: 1 for letter in SHARP_ORDER[:n]}
    return {letter: -1 for letter in FLAT_ORDER[:-n]}


def key_from_name(name: str) -> str:
    """'E♭ minor' / 'Ebm' / 'F# major' -> ABC key 'Ebm' / 'F#'."""
    name = name.replace("♭", "b").replace("♯", "#").strip()
    m = re.match(r"^([A-G][b#]?)\s*(m|min|minor|maj|major)?$", name, re.I)
    if not m:
        return "C"
    tonic = m.group(1)[0].upper() + m.group(1)[1:]
    minor = (m.group(2) or "").lower() in ("m", "min", "minor")
    key = tonic + ("m" if minor else "")
    return key if key in KEY_SIGS else ("Am" if minor else "C")


CHORDS = [((0, 4, 7), ""), ((0, 3, 7), "m"), ((0, 4, 7, 10), "7"), ((0, 3, 7, 10), "m7"), ((0, 4, 7, 11), "maj7"),
          ((0, 3, 6), "dim"), ((0, 5, 7), "sus4")]


def chord_name(pcs: dict[int, float], flats: bool) -> str | None:
    if not pcs:
        return None
    best, name = 0.0, None
    names = PITCH_NAMES_FLAT if flats else PITCH_NAMES_SHARP
    for root in range(12):
        for shape, suffix in CHORDS:
            have = sum(pcs.get((root + s) % 12, 0) for s in shape)
            miss = sum(1 for s in shape if pcs.get((root + s) % 12, 0) == 0)
            score = have - 0.6 * miss * (max(pcs.values()) or 1) - 0.05 * len(shape)
            if root in pcs:
                score += 0.2 * pcs[root]
            if score > best:
                best, name = score, names[root].replace("♭", "b") + suffix
    return name


def midi_to_abc(path: Path, title: str = "Uploaded melody") -> dict:
    """A MIDI file as an ABC score: one melody voice (the highest sounding note of the pitched tracks at each 16th),
    chord names per bar from all pitched notes, the file's tempo, metre and key (or an estimated key)."""
    import mido

    try:
        mid = mido.MidiFile(str(path))
    except Exception as error:  # noqa: BLE001 - an unreadable file is the person's to know about
        raise InputError(f"this MIDI file could not be read: {error}") from error
    tpb = mid.ticks_per_beat or 480
    tempo, num, den, key_meta = 500000, 4, 4, None
    notes = []  # (start_tick, end_tick, pitch, channel)
    for track in mid.tracks:
        t = 0
        on: dict[tuple[int, int], int] = {}
        for msg in track:
            t += msg.time
            if msg.type == "set_tempo" and tempo == 500000:
                tempo = msg.tempo
            elif msg.type == "time_signature" and (num, den) == (4, 4):
                num, den = msg.numerator, msg.denominator
            elif msg.type == "key_signature" and key_meta is None:
                key_meta = msg.key
            elif msg.type == "note_on" and msg.velocity > 0:
                on[(msg.channel, msg.note)] = t
            elif msg.type in ("note_off", "note_on"):
                start = on.pop((msg.channel, msg.note), None)
                if start is not None and t > start:
                    notes.append((start, t, msg.note, msg.channel))
    pitched = [n for n in notes if n[3] != 9]
    if not pitched:
        raise InputError("this MIDI file has no pitched notes (only drums or nothing)")
    bpm = round(60_000_000 / tempo)
    step = max(1, tpb // 4)  # one 16th
    total_steps = max(n[1] for n in pitched) // step + 1
    if total_steps > 16 * 400:
        raise InputError("this MIDI file is too long to turn into a score here (over 400 bars)")
    top = [-1] * total_steps
    for s, e, p, _ in pitched:
        for i in range(s // step, max(s // step + 1, e // step)):
            if i < total_steps and p > top[i]:
                top[i] = p
    # key: the file's, else estimated from note durations
    if key_meta:
        key = key_from_name(key_meta)
    else:
        prof = np.zeros(12)
        for s, e, p, _ in pitched:
            prof[p % 12] += e - s
        key = key_from_name(estimate_key(prof / prof.sum())[0])
    sig = key_signature(key)
    flats = KEY_SIGS.get(key, 0) < 0
    spell = FLAT_SPELL if flats else SHARP_SPELL
    unit_per_bar = num * 16 // den  # 16ths in a bar
    bars, chords = [], []
    for b in range(0, total_steps, unit_per_bar):
        pcs: dict[int, float] = {}
        lo, hi = b * step, (b + unit_per_bar) * step
        for s, e, p, _ in pitched:
            ov = min(e, hi) - max(s, lo)
            if ov > 0:
                pcs[p % 12] = pcs.get(p % 12, 0) + ov
        chords.append(chord_name(pcs, flats))
    # melody, bar by bar, merging equal consecutive 16ths into notes (a new note starts where a MIDI note starts)
    starts = {s // step for s, _, p, _ in pitched}
    out_bars = []
    for bi, b in enumerate(range(0, total_steps, unit_per_bar)):
        acc: dict[tuple[int, int], int] = {}
        tokens = []
        i = b
        end = min(b + unit_per_bar, total_steps)
        while i < b + unit_per_bar:
            p = top[i] if i < end else -1
            j = i + 1
            while j < b + unit_per_bar and (top[j] if j < end else -1) == p and (p < 0 or j not in starts):
                j += 1
            length = j - i
            if p < 0:
                tok = "z"
            else:
                li, a = spell[p % 12]
                octave_key = (li, (p - [0, 2, 4, 5, 7, 9, 11][li] - a) // 12)
                implied = acc.get(octave_key, sig.get(li, 0))
                mark = "" if a == implied else {1: "^", -1: "_", 0: "="}[a]
                acc[octave_key] = a
                tok = mark + abc_pitch(p, (li, a))
            tokens.append(tok + (str(length) if length != 1 else ""))
            i = j
        chord = chords[bi]
        if chord and tokens:
            tokens[0] = f'"{chord}"' + tokens[0]
        out_bars.append(" ".join(tokens))
    # trim trailing empty bars
    while out_bars and set(out_bars[-1].replace('"', " ").split()) <= {f"z{unit_per_bar}", "z"}:
        out_bars.pop()
    lines = [" | ".join(out_bars[k:k + 4]) + " |" for k in range(0, len(out_bars), 4)]
    abc = "\n".join([f"X:1", f"T:{title}", f"M:{num}/{den}", "L:1/16", f"Q:1/4={bpm}", f"K:{key}", *lines])
    seconds = mido.MidiFile(str(path)).length
    return {"abc": abc, "bpm": bpm, "timesignature": num, "key": key, "bars": len(out_bars), "seconds": round(seconds, 2),
            "notes": len(pitched), "tracks": len(mid.tracks)}


ABC_KEY_TO_ACE = lambda k: (k[:-1] if k.endswith("m") else k).replace("b", "♭") + (" minor" if k.endswith("m") else " major")  # noqa: E731


class Inputs:
    """The uploads of the app, one folder each: <root>/<id>/original.<ext>, info.json, audio.wav / score.abc."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def folder(self, uid: str) -> Path:
        if not re.fullmatch(r"u[0-9a-f]{10}", uid or ""):
            raise InputError("no such upload")
        return self.root / uid

    def info(self, uid: str) -> dict:
        path = self.folder(uid) / "info.json"
        if not path.is_file():
            raise InputError("no such upload")
        return json.loads(path.read_text())

    def list(self) -> list[dict]:
        out = []
        for p in sorted(self.root.glob("u*/info.json"), key=lambda q: -q.stat().st_mtime):
            try:
                out.append(json.loads(p.read_text()))
            except (OSError, ValueError):
                pass
        return out

    def save(self, name: str, data: bytes) -> dict:
        if len(data) > MAX_BYTES:
            raise InputError(f"the file is over {MAX_BYTES // (1024 * 1024)} MB")
        if not data:
            raise InputError("the file is empty")
        kind = kind_of(name)
        uid = "u" + uuid.uuid4().hex[:10]
        folder = self.root / uid
        folder.mkdir(parents=True)
        ext = Path(name).suffix.lower()
        original = folder / f"original{ext}"
        original.write_bytes(data)
        info = {"id": uid, "name": safe_name(name), "kind": kind, "bytes": len(data), "at": time.time()}
        try:
            if kind == "midi":
                info.update(midi_to_abc(original, title=Path(info["name"]).stem[:60]))
                (folder / "score.abc").write_text(info["abc"])
                info["ace_key"] = ABC_KEY_TO_ACE(info["key"])
                info["becomes"] = "an ABC score ACE Music follows (melody and chords kept, style from your brief)"
                info["uses"] = ["score"]
            else:
                wav = folder / "audio.wav"
                done = subprocess.run([ffmpeg(), "-v", "error", "-y", "-i", str(original), "-vn", "-map", "0:a:0",
                                       "-t", str(MAX_SECONDS), "-ac", "2", "-ar", "48000", str(wav)],
                                      capture_output=True, timeout=600)
                if done.returncode != 0 or not wav.is_file():
                    raise InputError("no audio track could be read from this file" +
                                     (f": {done.stderr.decode(errors='replace')[-160:]}" if done.stderr else ""))
                subprocess.run([ffmpeg(), "-v", "error", "-y", "-i", str(wav), "-b:a", "192k", str(folder / "audio.mp3")],
                               capture_output=True, timeout=600)
                info.update(analyse_audio(wav))
                info["extracted_from_video"] = kind == "video"
                info["becomes"] = ("48 kHz audio" + (" (the video's sound track)" if kind == "video" else "") +
                                   ": its length, and estimated tempo and key, can set a take's plan")
                info["uses"] = ["cover (SheetSage2 transcribes it into a score ACE Music follows)",
                                "reference values (length, tempo, key)"]
                info["limits"] = ("continuing it and using it as a sound reference go through HoppouAI's community encoder "
                                  "(approximate: the join can be audible); a cover follows a SheetSage2 "
                                  "transcription of it, whose mistakes carry over")
        except InputError:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        (folder / "info.json").write_text(json.dumps(info, indent=1))
        return info
