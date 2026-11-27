"""FFmpeg Post-Production Helpers for Sony a6700 Open Gate 3:2 Footage.

Provides:
  1. Lossless 3:2 MP4 container remux (with Gyroflow `rtmd` preservation warning).
  2. 97.7% vertical aspect-ratio correction for contributed `5952x3876` Open Gate clips.
  3. Simultaneous single-pass `3:2 Master + 16:9 Horizontal + 9:16 Vertical` deliverables
     with automatic `ffprobe` dimension detection (or explicit `--width` / `--height`).
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


def probe_video_dimensions(input_mp4: Path, ffprobe_bin: str = "ffprobe") -> tuple[int, int] | None:
    """Inspect source video width x height via ffprobe when available."""
    exe = shutil.which(ffprobe_bin)
    if not exe or not input_mp4.is_file():
        return None
    try:
        res = subprocess.run(
            [
                exe, "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height",
                "-of", "json",
                str(input_mp4),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if res.returncode != 0:
            return None
        streams = json.loads(res.stdout).get("streams", [])
        if streams and streams[0].get("width") and streams[0].get("height"):
            return int(streams[0]["width"]), int(streams[0]["height"])
    except Exception:
        return None
    return None


def compute_deliverable_crops(width: int = 3840, height: int = 2560, fix_977_stretch: bool = False) -> dict:
    """Pure geometry helper returning exact even-pixel FFmpeg dimensions for 3:2, 16:9, and 9:16."""
    if width <= 0 or height <= 0:
        raise ValueError("Dimensions must be positive")
    master_w = width - (width % 2)
    master_h = round(height * 0.97734375) if fix_977_stretch else height
    master_h -= master_h % 2

    # 16:9 horizontal center crop inside 3:2 master
    h_16x9 = round(master_w * 9 / 16)
    h_16x9 -= h_16x9 % 2
    h_16x9 = min(h_16x9, master_h)

    # 9:16 vertical center crop inside 3:2 master
    w_9x16 = round(master_h * 9 / 16)
    w_9x16 -= w_9x16 % 2
    w_9x16 = min(w_9x16, master_w)

    return {
        "master_3x2": (master_w, master_h),
        "horizontal_16x9": (master_w, h_16x9),
        "vertical_9x16": (w_9x16, master_h),
    }


def build_remux_command(input_mp4: Path, output_mp4: Path, ffmpeg_bin: str = "ffmpeg") -> list[str]:
    return [
        ffmpeg_bin, "-y",
        "-i", str(input_mp4),
        "-map", "0:v:0",
        "-map", "0:a?",
        "-c", "copy",
        "-aspect", "3:2",
        "-movflags", "+faststart",
        str(output_mp4),
    ]


def build_multi_aspect_command(
    input_mp4: Path,
    out_dir: Path,
    *,
    width: int | None = None,
    height: int | None = None,
    fix_977_stretch: bool = False,
    prores: bool = False,
    ffmpeg_bin: str = "ffmpeg",
) -> tuple[list[str], dict[str, Path]]:
    if width is None or height is None:
        detected = probe_video_dimensions(input_mp4)
        src_w, src_h = detected if detected is not None else (3840, 2560)
        width = width or src_w
        height = height or src_h

    crops = compute_deliverable_crops(width, height, fix_977_stretch=fix_977_stretch)
    mw, mh = crops["master_3x2"]
    hw, hh = crops["horizontal_16x9"]
    vw, vh = crops["vertical_9x16"]

    stem = input_mp4.stem
    ext = ".mov" if prores else ".mp4"
    outputs = {
        "3x2": out_dir / f"{stem}_3x2_opengate{ext}",
        "16x9": out_dir / f"{stem}_16x9_horizontal{ext}",
        "9x16": out_dir / f"{stem}_9x16_vertical{ext}",
    }

    scale_prefix = f"scale={mw}:{mh}:flags=lanczos,setsar=1," if fix_977_stretch else "setsar=1,"
    filter_complex = (
        f"[0:v]{scale_prefix}split=3[s32][s169][s916];"
        f"[s32]crop={mw}:{mh}:0:0[v32];"
        f"[s169]crop={hw}:{hh}:0:(ih-{hh})/2[v169];"
        f"[s916]crop={vw}:{vh}:(iw-{vw})/2:0[v916]"
    )

    vcodec = ["-c:v", "prores_ks", "-profile:v", "3"] if prores else ["-c:v", "libx264", "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p"]
    acodec = ["-c:a", "pcm_s16le"] if prores else ["-c:a", "aac", "-b:a", "256k"]

    cmd = [
        ffmpeg_bin, "-y",
        "-i", str(input_mp4),
        "-filter_complex", filter_complex,
        "-map", "[v32]", "-map", "0:a?", *vcodec, *acodec, str(outputs["3x2"]),
        "-map", "[v169]", "-map", "0:a?", *vcodec, *acodec, str(outputs["16x9"]),
        "-map", "[v916]", "-map", "0:a?", *vcodec, *acodec, str(outputs["9x16"]),
    ]
    return cmd, outputs


def run_ffmpeg_action(cmd: list[str], progress=print) -> int:
    exe = shutil.which(cmd[0])
    if not exe:
        raise RuntimeError("`ffmpeg` was not found in PATH. Install FFmpeg to run post-production helpers.")
    progress("[POST] Tip: Always stabilize raw Sony `.MP4` clips in Gyroflow BEFORE remuxing or cropping,")
    progress("       because FFmpeg strips Sony's `rtmd` IBIS/gyroscope telemetry stream!")
    progress("[POST] Executing: " + " ".join(cmd))
    completed = subprocess.run(cmd)
    return int(completed.returncode)
