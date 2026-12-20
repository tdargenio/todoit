"""Record the Store trailer from the real app and encode every format.

    python packaging/trailer/make_trailer.py

Outputs to store/video/:
  ToDoIt-trailer-1920x1080.mp4           Store trailer (H.264 High, AAC 48 kHz stereo, 1920x1080)
  ToDoIt-trailer-thumbnail-1920x1080.png Store trailer thumbnail
  ToDoIt-vertical-1080x1920.mp4          TikTok / Reels / Shorts cut
Needs ffmpeg on PATH. The demo itself is packaging/trailer/demo.js.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "store" / "video"
FRAMES = ROOT / "build" / "trailer" / "frames"
FAST = 1.45          # the app walkthrough plays this much faster than real time
SLOW_HEAD, SLOW_TAIL = 4.9, 5.4  # opening and closing title cards play at real speed (seconds)


def run(cmd, **kw):
    print(">", " ".join(str(c) for c in cmd[:3]), "...")
    subprocess.run(cmd, check=True, cwd=ROOT, **kw)


def main():
    data = Path(tempfile.mkdtemp(prefix="todoit-trailer-"))
    shutil.rmtree(FRAMES.parent, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)

    # 1. fresh demo data (about 10 weeks of realistic use), plus a second notebook page to turn to
    run([sys.executable, "packaging/store_demo_data.py", str(data)], stdout=subprocess.DEVNULL)
    sys.path.insert(0, str(ROOT))
    from todoit.core.service import create_service
    svc = create_service(str(data / "todoit.db"), wipe_legacy=False, seed_first_run=False)
    nb = next(n for n in svc.dispatch("notes.list", {})["notebooks"] if n["name"] == "Personal")["id"]
    svc.dispatch("notes.save_page", {"notebook_id": nb, "title": "Gift ideas", "paper": "Sky", "lines": [
        {"text": "Sam: film camera", "done": True}, {"text": "Mom: pottery class", "done": False},
        {"text": "Priya: the good olive oil", "done": False}]})
    svc.close() if hasattr(svc, "close") else None

    # 2. record the real app playing demo.js
    env = dict(os.environ, TODOIT_DEV="1", TODOIT_DATA_DIR=str(data), TODOIT_RECORD="packaging/trailer/record.json")
    run([sys.executable, "-m", "todoit"], env=env, timeout=300)

    # 3. retime: title cards at real speed, the walkthrough sped up
    pairs = re.findall(r"file '(f\d+\.jpg)'\nduration ([\d.]+)", (FRAMES / "timing.txt").read_text())
    total = sum(float(d) for _, d in pairs)
    clock, lines = 0.0, []
    for f, d in pairs:
        d = float(d)
        slow = clock < SLOW_HEAD or clock > total - SLOW_TAIL
        lines.append(f"file '{f}'\nduration {d if slow else d / FAST:.4f}")
        clock += d
    lines.append(f"file '{pairs[-1][0]}'")
    (FRAMES / "timing2.txt").write_text("\n".join(lines))

    # 4. encode
    trailer = OUT / "ToDoIt-trailer-1920x1080.mp4"
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(FRAMES / "timing2.txt"),
         "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
         "-filter_complex", "[0:v]fps=30,scale=1920:1080:in_range=full:out_range=tv,format=yuv420p[v]",
         "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", "17",
         "-color_range", "tv", "-movflags", "+faststart", "-c:a", "aac", "-b:a", "384k", "-ar", "48000", "-shortest", str(trailer)])
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-sseof", "-1", "-i", str(trailer), "-vframes", "1", "-update", "1",
         str(OUT / "ToDoIt-trailer-thumbnail-1920x1080.png")])
    font = "C\\:/Windows/Fonts/"
    vert = ("[0:v]split[a][b];[a]scale=-2:1920,crop=1080:1920,boxblur=40:2,eq=brightness=-0.12[bg];[b]scale=1080:-2[fg];"
            "[bg][fg]overlay=0:(H-h)/2+60,"
            f"drawtext=fontfile='{font}georgia.ttf':text='The to-do list':fontcolor=0xEAF3FF:fontsize=86:x=(w-tw)/2:y=330,"
            f"drawtext=fontfile='{font}georgiai.ttf':text='that remembers for you':fontcolor=0x00E5FF:fontsize=86:x=(w-tw)/2:y=440,"
            f"drawtext=fontfile='{font}segoeui.ttf':text='To-Do It  ·  Microsoft Store':fontcolor=0xD9B77A:fontsize=40:x=(w-tw)/2:y=1520,"
            "format=yuv420p[v]")
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(trailer), "-filter_complex", vert,
         "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", "19",
         "-movflags", "+faststart", "-c:a", "copy", str(OUT / "ToDoIt-vertical-1080x1920.mp4")])
    shutil.rmtree(data, ignore_errors=True)
    print("done:", OUT)


if __name__ == "__main__":
    main()
