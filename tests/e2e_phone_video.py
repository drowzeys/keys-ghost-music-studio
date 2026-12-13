"""Phone-width "Save as video": a 390x844 touch browser opens a finished take, presses "Save as video", receives an
MP4 (no Web Share in headless Chromium, so the download path) and checks it is under 5 MB and decodes fully.

    python tests/e2e_phone_video.py <base> <project id> <node id>
"""
import asyncio, glob, subprocess, sys
from pathlib import Path
from playwright.async_api import async_playwright

async def main(base, pid, nid):
    exe = sorted(glob.glob(str(Path.home() / ".cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")))[-1]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=exe)
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True, has_touch=True,
                                  accept_downloads=True)
        pg = await ctx.new_page()
        await pg.goto(f"{base}/?song={pid}")
        await pg.wait_for_selector(f".node[data-node='{nid}']")
        await pg.locator(f".node[data-node='{nid}']").click()
        await pg.wait_for_selector("#takePanel[open]")
        async with pg.expect_download(timeout=300000) as d:
            await pg.locator("#takeFoot button.primary[data-tp='video'][data-aspect='1:1']").click()  # the main download
        dl = await d.value
        out = Path("data/e2e") / dl.suggested_filename
        await dl.save_as(out)
        await pg.screenshot(path="data/e2e/phone-video.png")
        size = out.stat().st_size
        dec = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-f", "null", "-"], capture_output=True, text=True)
        import json as _j
        probe = _j.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                         "stream=codec_type,codec_name,profile,level,pix_fmt,width,height,r_frame_rate,avg_frame_rate,sample_aspect_ratio,sample_rate,channels:format=duration,size",
                                         "-of", "json", str(out)], capture_output=True, text=True).stdout)
        v = next(x for x in probe["streams"] if x["codec_type"] == "video")
        a = next(x for x in probe["streams"] if x["codec_type"] == "audio")
        # X (Twitter) and Photos: H.264 High <= 4.2, yuv420p, constant 24 fps, SAR 1:1, even 1080 sizes, AAC-LC stereo
        assert v["codec_name"] == "h264" and v["profile"] == "High" and int(v["level"]) <= 42 and v["pix_fmt"] == "yuv420p"
        assert v["r_frame_rate"] == v["avg_frame_rate"] == "24/1" and v.get("sample_aspect_ratio", "1:1") == "1:1"
        assert v["width"] == 1080 and v["height"] in (1080, 1920)
        assert a["codec_name"] == "aac" and a["profile"] == "LC" and a["channels"] == 2 and a["sample_rate"] in ("44100", "48000")
        info = _j.dumps({"video": v, "audio": a, "format": probe["format"]})
        assert out.suffix == ".mp4"
        print("file:", out.name, "bytes:", size, "under 5 MB:", size < 5_000_000, "decodes cleanly:", dec.returncode == 0 and not dec.stderr.strip())
        print(info)
        assert size < 5_000_000 and dec.returncode == 0
        await b.close()

asyncio.run(main(*sys.argv[1:4]))
