#!/usr/bin/env python3
"""Build the Pehchan narrated demo video from the deck slides.

Scene per slide: slide PNG + espeak-ng narration of that slide's script.
Total runtime is printed and must stay under 5 minutes for the
HackerEarth Video URL field. Output: slides/pehchan-demo.mp4 (1280x720).
"""
from __future__ import annotations

import subprocess
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_deck  # noqa: E402

ROOT = make_deck.ROOT


def _wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / float(w.getframerate())


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"failed: {' '.join(map(str,cmd))}\n{r.stderr[-1500:]}")
    return r


def main():
    out_dir = ROOT / "slides"
    pngs, _pdf, narrations = make_deck.render_all(out_dir)
    work = out_dir / "video_work"
    work.mkdir(exist_ok=True)
    scenes = []
    total = 0.0
    for i, png in enumerate(pngs, start=1):
        wav = work / f"scene-{i:02d}.wav"
        txt = work / f"scene-{i:02d}.txt"
        txt.write_text(narrations[i])
        _run(["espeak-ng", "-v", "en", "-s", "150", "-f", str(txt), "-w", str(wav)])
        dur = _wav_seconds(wav) + 0.8
        total += dur
        mp4 = work / f"scene-{i:02d}.mp4"
        _run([
            "ffmpeg", "-y", "-loop", "1", "-framerate", "10", "-i", str(png), "-i", str(wav),
            "-filter_complex", "[1:a]apad=pad_dur=0.8[a];[0:v]scale=1280:720,format=yuv420p[v]",
            "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast",
            "-crf", "23", "-c:a", "aac", "-b:a", "96k", "-t", f"{dur:.2f}", str(mp4),
        ])
        scenes.append(mp4)
        print(f"scene {i}: {dur:.1f}s")
    concat_list = work / "concat.txt"
    concat_list.write_text("".join(f"file '{p.name}'\n" for p in scenes))
    final = out_dir / "pehchan-demo.mp4"
    _run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list),
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-c:a", "aac", "-b:a", "96k", str(final),
    ])
    print(f"TOTAL {total:.1f}s ({total/60:.2f} min) -> {final} ({final.stat().st_size/1048576:.1f} MB)")
    if total >= 300:
        print("WARNING: exceeds 5 minutes!", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
