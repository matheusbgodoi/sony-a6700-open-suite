"""Zero-Camera-Write Open Gate 3:2 + 16:9 + 9:16 Framing & 94-IRE Waveform HUD.

Works with HDMI/UVC capture cards (`--source 0`), video files, image / Sony `.ARW`
folders (`--source ./stills_dir`), or synthetic `--demo` mode (plus headless PNG
frame export `--save-frame`). Touches zero camera memory bytes.
"""
from __future__ import annotations

from pathlib import Path
import numpy as np

SLOG3_CLIP_IRE = 94.0
SUPPORTED_IMAGE_EXTS: frozenset[str] = frozenset({
    ".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp", ".arw", ".dng",
})


def center_crop_box(width: int, height: int, aspect: float) -> tuple[int, int, int, int]:
    """Return `(x, y, w, h)` centered crop matching `aspect` inside `width x height`."""
    target_w = round(height * aspect)
    if target_w <= width:
        return ((width - target_w) // 2, 0, target_w, height)
    target_h = round(width / aspect)
    return (0, (height - target_h) // 2, width, target_h)


def list_folder_frames(folder: Path) -> list[Path]:
    """Return sorted supported image and Sony `.ARW` RAW files inside `folder`."""
    if not folder.is_dir():
        return []
    return sorted(
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_IMAGE_EXTS
    )


def _extract_largest_embedded_jpeg(raw_bytes: bytes) -> bytes | None:
    """Extract the largest embedded JPEG preview stream (`FFD8..FFD9`) from a Sony `.ARW` file."""
    best: bytes | None = None
    pos = 0
    while True:
        soi = raw_bytes.find(b"\xff\xd8\xff", pos)
        if soi < 0:
            break
        eoi = raw_bytes.find(b"\xff\xd9", soi + 4)
        if eoi < 0:
            break
        cand = raw_bytes[soi : eoi + 2]
        if best is None or len(cand) > len(best):
            best = cand
        pos = soi + 3
    return best


def load_image_or_raw_bgr(path: Path) -> np.ndarray:
    """Load a standard image or Sony `.ARW` / `.DNG` file into an OpenCV BGR `uint8` array."""
    import cv2

    suffix = path.suffix.lower()
    if suffix in (".arw", ".dng"):
        try:
            import rawpy  # type: ignore
            with rawpy.imread(str(path)) as raw:
                rgb = raw.postprocess(use_camera_wb=True, half_size=True, output_bps=8)
                return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        except ImportError:
            jpeg_blob = _extract_largest_embedded_jpeg(path.read_bytes())
            if jpeg_blob is not None:
                arr = np.frombuffer(jpeg_blob, dtype=np.uint8)
                decoded = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if decoded is not None:
                    return decoded
            raise RuntimeError(f"Could not decode RAW preview from {path.name} (install optional `rawpy` for full demosaic).")

    data = np.fromfile(str(path), dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"Could not decode image file: {path}")
    return img


def compute_luma_waveform(frame_bgr: np.ndarray, out_w: int = 280, out_h: int = 112) -> np.ndarray:
    """Compute a BT.709 0..100 IRE luma waveform scope (`uint8` HxW)."""
    arr = np.asarray(frame_bgr)
    if arr.ndim != 3 or arr.shape[2] < 3:
        raise ValueError("Expected HxWx3 BGR image")
    h, w = arr.shape[:2]
    if h == 0 or w == 0:
        return np.zeros((out_h, out_w), dtype=np.uint8)

    luma = 0.0722 * arr[..., 0].astype(np.float32) + 0.7152 * arr[..., 1].astype(np.float32) + 0.2126 * arr[..., 2].astype(np.float32)
    ire = np.clip(luma / 255.0 * 100.0, 0.0, 100.0)
    cols = np.arange(out_w)
    src_cols = np.minimum(w - 1, (cols * w) // out_w)
    sampled = ire[:, src_cols]

    bins = np.clip(np.round(sampled / 100.0 * (out_h - 1)).astype(np.int64), 0, out_h - 1)
    rows = out_h - 1 - bins
    scope = np.zeros((out_h, out_w), dtype=np.float64)
    np.add.at(scope, (rows.ravel(), np.broadcast_to(cols, (h, out_w)).ravel()), 1.0)
    mx = scope.max(axis=0, keepdims=True)
    mx[mx == 0] = 1.0
    return np.clip(scope / mx * 255.0, 0, 255).astype(np.uint8)


def generate_synthetic_3x2_scene(width: int = 1440, height: int = 960, phase: float = 0.25) -> np.ndarray:
    """Render a clean cinema test canvas (3:2 aspect) for `--demo` and UI previews."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    nx = xx / max(width - 1, 1)
    ny = yy / max(height - 1, 1)

    b = 38 + 95 * (1.0 - ny) + 35 * np.sin(2 * np.pi * (nx + phase))
    g = 32 + 78 * (1.0 - ny * 0.8) + 45 * nx
    r = 28 + 135 * np.exp(-((nx - 0.5) ** 2 + (ny - 0.46) ** 2) / 0.11)

    frame = np.stack([b, g, r], axis=-1)
    ramp_h = max(24, height // 12)
    step_idx = np.floor(nx * 10.0) / 9.0
    ramp_val = 18.0 + step_idx * 226.0
    frame[height - ramp_h - 18 : height - 18, width // 6 : width * 5 // 6, :] = ramp_val[
        height - ramp_h - 18 : height - 18, width // 6 : width * 5 // 6, None
    ]
    return np.clip(frame, 0, 255).astype(np.uint8)


def render_hud_overlay(
    frame_bgr: np.ndarray,
    *,
    show_3x2: bool = True,
    show_16x9: bool = True,
    show_9x16: bool = True,
    show_waveform: bool = True,
    label: str = "SONY a6700 OPEN GATE 3:2 (3840x2560)  |  10-BIT 4:2:2  |  ZERO-FLASH RAM",
) -> np.ndarray:
    """Draw simultaneous 3:2, 16:9, and 9:16 framing guides + 94-IRE S-Log3 waveform."""
    import cv2

    canvas = frame_bgr.copy()
    h, w = canvas.shape[:2]

    if show_3x2:
        x, y, cw, ch = center_crop_box(w, h, 3 / 2)
        cv2.rectangle(canvas, (x + 2, y + 2), (x + cw - 3, y + ch - 3), (90, 230, 120), 2)
        cv2.putText(canvas, "3:2 OPEN GATE MASTER (3840x2560)", (x + 18, y + 34), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (90, 230, 120), 2, cv2.LINE_AA)

    if show_16x9:
        x, y, cw, ch = center_crop_box(w, h, 16 / 9)
        cv2.rectangle(canvas, (x, y), (x + cw - 1, y + ch - 1), (255, 195, 60), 2)
        cv2.putText(canvas, "16:9 YOUTUBE / CINEMA (3840x2160)", (x + 18, y + 28), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (255, 195, 60), 2, cv2.LINE_AA)

    if show_9x16:
        x, y, cw, ch = center_crop_box(w, h, 9 / 16)
        cv2.rectangle(canvas, (x, y), (x + cw - 1, y + ch - 1), (195, 135, 255), 2)
        cv2.putText(canvas, "9:16 REELS / SHORTS (1440x2560)", (x + 14, y + 92), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (195, 135, 255), 2, cv2.LINE_AA)

    pill_w = min(w - 40, 760)
    overlay = canvas.copy()
    cv2.rectangle(overlay, (w - pill_w - 20, 16), (w - 20, 54), (16, 18, 24), -1)
    cv2.addWeighted(overlay, 0.78, canvas, 0.22, 0, canvas)
    cv2.putText(canvas, label, (w - pill_w - 6, 41), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (235, 240, 245), 1, cv2.LINE_AA)

    if show_waveform:
        wf = compute_luma_waveform(frame_bgr, out_w=280, out_h=112)
        wf_bgr = np.zeros((112, 280, 3), dtype=np.uint8)
        wf_bgr[..., 0] = (wf * 0.45).astype(np.uint8)
        wf_bgr[..., 1] = wf
        wf_bgr[..., 2] = (wf * 0.35).astype(np.uint8)
        clip_row = max(0, min(111, round((1.0 - SLOG3_CLIP_IRE / 100.0) * 111)))
        wf_bgr[clip_row, :] = (60, 60, 255)  # Red 94 IRE S-Log3 clip line

        bx, by = 24, h - 112 - 28
        sub = canvas[by - 24 : by + 112 + 6, bx - 6 : bx + 280 + 6]
        dark = np.full_like(sub, (14, 16, 20))
        cv2.addWeighted(dark, 0.82, sub, 0.18, 0, sub)
        canvas[by : by + 112, bx : bx + 280] = wf_bgr
        cv2.rectangle(canvas, (bx - 1, by - 1), (bx + 280, by + 112), (90, 100, 115), 1)
        cv2.putText(canvas, "LUMA WAVEFORM (RED = 94 IRE S-LOG3 CLIP)", (bx, by - 7), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (200, 210, 220), 1, cv2.LINE_AA)

    return canvas


def run_hud(source: str | None = None, demo: bool = False, save_frame: Path | None = None) -> int:
    import cv2

    if save_frame is not None:
        if source is not None and Path(source).exists():
            src_path = Path(source)
            if src_path.is_dir():
                frames = list_folder_frames(src_path)
                if not frames:
                    raise RuntimeError(f"No supported images or .ARW files found in folder: {src_path}")
                scene = load_image_or_raw_bgr(frames[0])
            elif src_path.suffix.lower() in SUPPORTED_IMAGE_EXTS:
                scene = load_image_or_raw_bgr(src_path)
            else:
                scene = generate_synthetic_3x2_scene(1440, 960)
        else:
            scene = generate_synthetic_3x2_scene(1440, 960)
        rendered = render_hud_overlay(scene)
        save_frame.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(save_frame), rendered)
        print(f"[HUD] Saved rendered Open Gate HUD frame to {save_frame}")
        return 0

    if demo or source is None:
        t = 0.0
        print("[HUD] Running interactive demo (`G` toggle guides, `W` toggle waveform, `Q` quit)...")
        show_guides = True
        show_wf = True
        while True:
            frame = generate_synthetic_3x2_scene(1200, 800, phase=t)
            out = render_hud_overlay(
                frame,
                show_3x2=show_guides,
                show_16x9=show_guides,
                show_9x16=show_guides,
                show_waveform=show_wf,
            )
            cv2.imshow("Sony a6700 Open Suite — Framing & S-Log3 Waveform HUD", out)
            key = cv2.waitKey(30) & 0xFF
            if key in (ord("q"), ord("Q"), 27):
                break
            if key in (ord("g"), ord("G")):
                show_guides = not show_guides
            if key in (ord("w"), ord("W")):
                show_wf = not show_wf
            t += 0.02
        cv2.destroyAllWindows()
        return 0

    src_path = Path(source)
    if src_path.is_dir() or (src_path.is_file() and src_path.suffix.lower() in SUPPORTED_IMAGE_EXTS):
        files = list_folder_frames(src_path) if src_path.is_dir() else [src_path]
        if not files:
            raise RuntimeError(f"No supported images or .ARW files found in {src_path}")
        idx = 0
        print(f"[HUD] Browsing {len(files)} image/RAW frame(s) (`N`/`P` next/prev, `Q` quit)...")
        while True:
            frame = load_image_or_raw_bgr(files[idx])
            out = render_hud_overlay(frame, label=f"FRAME {idx + 1}/{len(files)}: {files[idx].name}")
            cv2.imshow("Sony a6700 Open Suite — Image / .ARW Folder HUD", out)
            key = cv2.waitKey(0) & 0xFF
            if key in (ord("q"), ord("Q"), 27):
                break
            if key in (ord("n"), ord("N"), ord(" ")):
                idx = (idx + 1) % len(files)
            elif key in (ord("p"), ord("P")):
                idx = (idx - 1) % len(files)
        cv2.destroyAllWindows()
        return 0

    cap = cv2.VideoCapture(int(source) if source.isdigit() else source)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video/capture source: {source}")
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            out = render_hud_overlay(frame)
            cv2.imshow("Sony a6700 Open Suite — Live HDMI/UVC HUD", out)
            if (cv2.waitKey(15) & 0xFF) in (ord("q"), ord("Q"), 27):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()
    return 0
