"""Original test inputs for the upload path, made from nothing: a 16-bar melody with chords as MIDI, the same melody
rendered to MP3 (additive synth, numpy) and an MP4 carrying that sound. No copyrighted material.

    python scripts/make_test_inputs.py tests/fixtures
"""
import subprocess, sys, wave
from pathlib import Path
import mido
import numpy as np

out = Path(sys.argv[1] if len(sys.argv) > 1 else "tests/fixtures")
out.mkdir(parents=True, exist_ok=True)
BPM, TPB = 96, 480
# an original tune in A minor: (midi note, beats)
melody = [(69, 1), (72, 1), (76, 1.5), (74, .5), (72, 1), (71, 1), (69, 2),
          (67, 1), (69, 1), (72, 1.5), (71, .5), (69, 2), (64, 2),
          (65, 1), (69, 1), (72, 1), (74, 1), (76, 2), (77, 1), (76, 1),
          (74, 1), (72, 1), (71, 1), (68, 1), (69, 4)] * 2
chords = [[57, 60, 64], [53, 57, 60], [48, 52, 55], [52, 56, 59]] * 4  # Am F C E, a bar each
mid = mido.MidiFile(ticks_per_beat=TPB)
lead, pad = mido.MidiTrack(), mido.MidiTrack()
mid.tracks += [lead, pad]
lead.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(BPM)))
lead.append(mido.MetaMessage("time_signature", numerator=4, denominator=4))
lead.append(mido.MetaMessage("key_signature", key="Am"))
for note, beats in melody:
    lead.append(mido.Message("note_on", note=note, velocity=90, time=0))
    lead.append(mido.Message("note_off", note=note, velocity=0, time=int(beats * TPB)))
for ch in chords:
    for i, n in enumerate(ch):
        pad.append(mido.Message("note_on", note=n, velocity=60, channel=1, time=0))
    for i, n in enumerate(ch):
        pad.append(mido.Message("note_off", note=n, velocity=0, channel=1, time=4 * TPB if i == 0 else 0))
mid.save(out / "original-melody.mid")

sr = 48000
beat = 60 / BPM
total = sum(b for _, b in melody) * beat
x = np.zeros(int(sr * (total + 1)), np.float32)
def tone(f, t0, dur, amp):
    n = int(dur * sr); t = np.arange(n) / sr
    env = np.minimum(1, t / 0.01) * np.exp(-2.5 * t)
    w = sum(np.sin(2 * np.pi * f * k * t) / k for k in (1, 2, 3)) * env * amp
    i = int(t0 * sr); x[i:i + n] += w[: len(x) - i]
t = 0.0
for note, beats in melody:
    tone(440 * 2 ** ((note - 69) / 12), t, beats * beat, 0.25); t += beats * beat
for bar, ch in enumerate(chords):
    for n in ch:
        tone(440 * 2 ** ((n - 69) / 12), bar * 4 * beat, 4 * beat, 0.08)
x /= max(1e-6, np.abs(x).max()) / 0.8
st = np.stack([x, x], 1)
with wave.open(str(out / "original-melody.wav"), "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes((st * 32767).astype(np.int16).tobytes())
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out / "original-melody.wav"), "-b:a", "160k", str(out / "original-melody.mp3")], check=True)
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x1a1030:s=320x240:r=10", "-i", str(out / "original-melody.mp3"),
                "-shortest", "-c:v", "libx264", "-c:a", "aac", str(out / "original-melody.mp4")], check=True)
(out / "original-melody.wav").unlink()
print("made", sorted(p.name for p in out.iterdir()))
