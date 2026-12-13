""""Save as video": the song as an MP4 a phone's Photos app takes (H.264 High yuv420p, AAC-LC stereo, +faststart),
made from the take's cover (or a Ghost title card when it has none) with a slow zoom, a progress bar and the title,
square 1080x1080 or 9:16 1080x1920 (SAR 1:1, constant 24 fps, High@4.1: X/Twitter-safe), kept under 5 MB: a still
picture needs very little video (x264 -tune stillimage), so most of the budget goes to the sound, its bitrate chosen from the length. When even 64 kbps sound would not
fit, the export says so and offers a shorter clip.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

BUDGET = int(os.environ.get("GMS_EXPORT_BUDGET", 4_600_000))
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SIZES = {"1:1": (1080, 1080), "9:16": (1080, 1920)}
VIDEO_KBPS = 100  # what a still with a moving bar and a slow zoom takes at 24 fps (checked after encoding, then corrected)
X_MAX_S = 140  # X (Twitter) standard accounts: videos up to 2 min 20 s


class TooLong(ValueError):
    pass


def esc(text: str) -> str:
    return (text or "").replace("\\", "\\\\").replace(":", "\\:").replace("'", "’").replace("%", "\\%")[:60]


def title_card(out: Path, title: str, w: int = 1080, h: int = 1080) -> Path:
    """A plain Ghost-branded card: Boo's violet and cyan on the dark, the title, "Ghost Music Studio"."""
    vf = (f"drawtext=fontfile={SERIF}:text='{esc(title)}':fontcolor=0xe9e6f5:fontsize={int(w * 0.075)}:x=(w-tw)/2:y=h*0.42,"
          f"drawtext=fontfile={SANS}:text='Ghost Music Studio':fontcolor=0x9b7bff:fontsize={int(w * 0.035)}:x=(w-tw)/2:y=h*0.56,"
          f"drawtext=fontfile={SANS}:text='made with ACE Music':fontcolor=0x5cf0ff:fontsize={int(w * 0.025)}:x=(w-tw)/2:y=h*0.62")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"gradients=s={w}x{h}:c0=0x06070c:c1=0x24104a:x0=0:y0=0:x1={w}:y1={h}:d=1", "-frames:v", "1",
                    "-vf", vf, str(out)], capture_output=True, timeout=60, check=True)
    return out


def seconds_of(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, timeout=60).stdout
    return float(out.strip() or 0)


def make_video(audio: Path, picture: Path | None, out: Path, title: str, aspect: str = "1:1", start: float = 0.0,
               length: float | None = None, zoom: bool = True) -> dict:
    """``length``/``start`` make a clip (an X clip: up to 140 s, with fades); without them the whole song."""
    w, h = SIZES.get(aspect, SIZES["1:1"])
    total = seconds_of(audio)
    dur = min(length or total, max(1.0, total - start))
    fade = bool(length) and dur < total - 0.5
    audio_kbps = int((BUDGET - 60_000) * 8 / dur / 1000) - VIDEO_KBPS
    if audio_kbps < 64:
        fit = int((BUDGET - 60_000) * 8 / 1000 / (64 + VIDEO_KBPS))
        raise TooLong(f"{dur:.0f} s does not fit in 5 MB with decent sound; a clip of up to {fit} s does (e.g. the chorus)")
    audio_kbps = min(256, audio_kbps)
    if picture is None:
        picture = title_card(out.with_name(out.stem + "-card.png"), title, w, h)
    fps = 24  # constant frame rate: X rejects very low or variable frame rate stills
    # the cover centred on a blurred copy of itself (9:16), a slow zoom, a thin progress bar and the title
    side = w
    base = (f"[1:v]scale={side}:{side}:force_original_aspect_ratio=increase,crop={side}:{side},setsar=1[pic];"
            + (f"[1:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=30:2,eq=brightness=-0.15[bg];"
               f"[bg][pic]overlay=0:(H-h)/2[still];" if aspect == "9:16" else "[pic]copy[still];"))
    frames = int(dur * fps) + fps
    move = (f"[still]zoompan=z='min(1.0+0.0005*on,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps}[z];"
            if zoom else f"[still]fps={fps},scale={w}:{h}[z];")
    bar_y = h - 46
    over = (f"[z]drawbox=x=60:y={bar_y}:w={w - 120}:h=6:color=0xffffff@0.25:t=fill,"
            f"drawbox=x=60:y={bar_y}:w='({w - 120})*t/{dur:.3f}':h=6:color=0x5cf0ff@0.9:t=fill,"
            f"drawtext=fontfile={SERIF}:text='{esc(title)}':fontcolor=white@0.92:fontsize={int(w * 0.04)}:x=60:y={bar_y - int(w * 0.07)}:"
            f"shadowcolor=black@0.6:shadowx=2:shadowy=2"
            + (f",fade=t=in:st=0:d=1,fade=t=out:st={max(0.0, dur - 1.5):.2f}:d=1.5" if fade else "")
            + ",setsar=1,format=yuv420p[v]")
    args = ["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", str(audio),
            "-loop", "1", "-framerate", str(fps), "-t", f"{dur:.2f}", "-i", str(picture),
            "-filter_complex", base + move + over, "-map", "[v]", "-map", "0:a",
            "-c:v", "libx264", "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p", "-tune", "stillimage",
            "-r", str(fps), "-fps_mode", "cfr",
            "-preset", "medium", "-crf", "30", "-maxrate", f"{VIDEO_KBPS * 2}k", "-bufsize", f"{VIDEO_KBPS * 4}k", "-g", str(fps * 10),
            "-c:a", "aac", "-b:a", f"{audio_kbps}k", "-ac", "2", "-ar", "48000",
            *(["-af", f"afade=t=in:st=0:d=1,afade=t=out:st={max(0.0, dur - 1.5):.2f}:d=1.5"] if fade else []),
            "-movflags", "+faststart", "-metadata", f"title={title}",
            "-metadata", "comment=Made with ACE Music (acemusic.ai), AI-generated", "-shortest", str(out)]
    subprocess.run(args, capture_output=True, timeout=1200, check=True)
    size = out.stat().st_size
    if size > BUDGET:  # the picture took more than planned: once more with the sound lowered by the overshoot
        over_kbps = int((size - BUDGET) * 8 / dur / 1000) + 8
        audio_kbps = max(48, audio_kbps - over_kbps)
        args[args.index("-b:a") + 1] = f"{audio_kbps}k"
        subprocess.run(args, capture_output=True, timeout=1200, check=True)
        size = out.stat().st_size
    return {"bytes": size, "seconds": round(dur, 1), "x_ok": dur <= X_MAX_S, "clip": fade, "audio_kbps": audio_kbps, "size": f"{w}x{h}", "fps": fps,
            "under_5mb": size < 5_000_000}
