#!/usr/bin/env python3
"""
colab_gpu_master.py — Colab GPU Optical-Flow Seam Locking & High-Res Mastering Pipeline

Part of scroll-world-gemini (https://github.com/pablocastilla/scroll-world-gemini),
adapted and modernized from oso95/scroll-world.

Dual-mode self-contained script (works for ANY N >= 2 scenes and all 4 architectures):
  1. Local Orchestrator Mode (default):
     - Validates raw clips + normalized 2K stills in `--work-dir` before touching GPU quota.
     - Allocates an ephemeral Google Colab GPU VM (`--gpu T4`, fallback `L4`) via `colab-cli`.
     - Uploads `upload_bundle.tar` + this script, streams CUDA mastering progress, downloads
       `mastered_bundle.tar` into `--out-dir`, verifies dimensions/codecs/`PSNR >= 40 dB`, and
       ALWAYS terminates the Colab session (`colab stop`) in a `finally:` block.
     - Pass `--local` to run locally (uses local CUDA GPU if available, or CPU PyTorch) without Colab.

  2. Remote Colab GPU Worker Mode (`--remote-worker`):
     - PyTorch CUDA antialiased bicubic resampling + 5-tap AMD FidelityFX Contrast-Adaptive Sharpening (CAS).
     - Frequency-separated 2K Retina WebP poster fusion (`2560x1440` desktop / `1080x1920` mobile) locked
       to post-codec `frame 0` (>42 dB PSNR, invisible poster -> video takeover).
     - Bidirectional OpenCV `DISOpticalFlow` + PyTorch CUDA `grid_sample` seam morphing with
       forward-backward occlusion gating across boundary windows (`dive <-> conn` in Arch B, or
       direct `dive_i[END] <-> dive_{i+1}[0]` in Arch C / A / A2), guaranteeing `PSNR >= 40 dB`.
     - Renders 3-column (`Left | Right | 8x Diff Heatmap`) Seam Audit Contact Sheets + `manifest.json`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw


def compute_psnr_arrays(a: np.ndarray, b: np.ndarray) -> float:
    af = a.astype(np.float64)
    bf = b.astype(np.float64)
    mse = float(np.mean((af - bf) ** 2))
    if mse <= 1e-10:
        return 100.0
    return 10.0 * math.log10((255.0 ** 2) / mse)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def resolve_binary(explicit: str | None, env_var: str, names: list[str], extra_paths: list[Path]) -> str:
    if explicit:
        if os.path.isfile(explicit):
            return explicit
        found = shutil.which(explicit)
        if found:
            return found
    env_val = os.environ.get(env_var)
    if env_val:
        if os.path.isfile(env_val):
            return env_val
        found = shutil.which(env_val)
        if found:
            return found
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    for cand in extra_paths:
        if cand.is_file():
            return str(cand)
    raise FileNotFoundError(f"Could not find required binary ({names[0]}). Put it on PATH or set ${env_var}.")


def default_colab_candidates() -> list[Path]:
    home = Path.home()
    return [
        home / ".local" / "bin" / "colab.exe",
        home / ".local" / "bin" / "colab",
    ]


# ==============================================================================
# GPU / PYTORCH MASTERING CORE (Runs on Remote Colab CUDA VM or Local Machine)
# ==============================================================================


def decode_video_rgb(video_path: Path, ffmpeg_bin: str = "ffmpeg", ffprobe_bin: str = "ffprobe") -> tuple[np.ndarray, str]:
    probe = subprocess.run(
        [
            ffprobe_bin, "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,r_frame_rate",
            "-of", "json", str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    st = json.loads(probe.stdout)["streams"][0]
    w, h = int(st["width"]), int(st["height"])
    fps = st.get("r_frame_rate", "24/1")

    raw = subprocess.run(
        [ffmpeg_bin, "-v", "error", "-i", str(video_path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
        check=True,
    ).stdout
    frame_bytes = w * h * 3
    n_frames = len(raw) // frame_bytes
    if n_frames < 2:
        raise RuntimeError(f"Decoded too few frames ({n_frames}) from {video_path}")
    return np.frombuffer(raw[: n_frames * frame_bytes], dtype=np.uint8).reshape((n_frames, h, w, 3)).copy(), fps


def decode_boundary_frames_rgb(video_path: Path, ffmpeg_bin: str = "ffmpeg", ffprobe_bin: str = "ffprobe") -> tuple[np.ndarray, np.ndarray, int]:
    frames, _ = decode_video_rgb(video_path, ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)
    return frames[0].copy(), frames[-1].copy(), int(frames.shape[0])


def encode_video_rgb(
    frames: np.ndarray,
    fps: str,
    out_path: Path,
    crf: int,
    gop: int,
    force_last_keyframe: bool = True,
    ffmpeg_bin: str = "ffmpeg",
) -> None:
    t_count, h, w, _ = frames.shape
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin, "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", fps, "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "slow", "-crf", str(crf), "-pix_fmt", "yuv420p",
        "-g", str(gop), "-keyint_min", str(gop), "-sc_threshold", "0",
    ]
    if force_last_keyframe and t_count > 2:
        cmd.extend(["-force_key_frames", f"expr:gte(n,{t_count - 1})"])
    cmd.extend(["-movflags", "+faststart", str(out_path)])

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    _, err_bytes = proc.communicate(input=frames.tobytes())
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg encode failed for {out_path}: {err_bytes.decode('utf-8', errors='ignore')}")


def gpu_resize_and_cas(
    frames_np: np.ndarray,
    target_w: int,
    target_h: int,
    cas_strength: float,
    device: Any,
    batch_size: int = 16,
) -> np.ndarray:
    """Antialiased GPU bicubic resampling + 5-tap AMD FidelityFX Contrast-Adaptive Sharpening."""
    import torch
    import torch.nn.functional as F

    out_chunks = []
    with torch.no_grad():
        for start in range(0, frames_np.shape[0], batch_size):
            batch = np.ascontiguousarray(frames_np[start : start + batch_size]).copy()
            x = torch.from_numpy(batch).to(device=device, dtype=torch.float32) / 255.0
            x = x.permute(0, 3, 1, 2).contiguous()

            if x.shape[2] != target_h or x.shape[3] != target_w:
                x = F.interpolate(
                    x, size=(target_h, target_w), mode="bicubic", align_corners=False, antialias=True
                ).clamp(0.0, 1.0)

            if cas_strength > 0.0:
                xp = F.pad(x, (1, 1, 1, 1), mode="replicate")
                c = xp[:, :, 1:-1, 1:-1]
                n = xp[:, :, 0:-2, 1:-1]
                s = xp[:, :, 2:, 1:-1]
                w = xp[:, :, 1:-1, 0:-2]
                e = xp[:, :, 1:-1, 2:]

                mn = torch.minimum(torch.minimum(torch.minimum(n, s), torch.minimum(w, e)), c)
                mx = torch.maximum(torch.maximum(torch.maximum(n, s), torch.maximum(w, e)), c)

                amp = torch.sqrt(torch.clamp(torch.minimum(mn, 1.0 - mx) / (mx + 1e-5), 0.0, 1.0))
                peak = -1.0 / (8.0 - 3.0 * cas_strength)
                weight = amp * peak
                sharpened = (c + (n + s + w + e) * weight) / (1.0 + 4.0 * weight)
                x = torch.clamp(sharpened, mn, mx).clamp(0.0, 1.0)

            out_b = (x.permute(0, 2, 3, 1) * 255.0).round().clamp(0.0, 255.0).to(torch.uint8).cpu().numpy()
            out_chunks.append(out_b)

    return np.concatenate(out_chunks, axis=0)


def compute_bidirectional_flow(img_a_rgb: np.ndarray, img_b_rgb: np.ndarray, flow_scale: float = 0.5) -> tuple[np.ndarray, np.ndarray]:
    import cv2

    h, w, _ = img_a_rgb.shape
    sw = max(64, int(round(w * flow_scale)))
    sh = max(64, int(round(h * flow_scale)))

    gray_a = cv2.cvtColor(cv2.resize(img_a_rgb, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
    gray_b = cv2.cvtColor(cv2.resize(img_b_rgb, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)

    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    dis.setFinestScale(1)
    dis.setPatchSize(8)
    dis.setPatchStride(3)
    dis.setGradientDescentIterations(24)

    f_ab = cv2.resize(dis.calc(gray_a, gray_b, None), (w, h), interpolation=cv2.INTER_LINEAR)
    f_ba = cv2.resize(dis.calc(gray_b, gray_a, None), (w, h), interpolation=cv2.INTER_LINEAR)

    f_ab[..., 0] *= w / float(sw)
    f_ab[..., 1] *= h / float(sh)
    f_ba[..., 0] *= w / float(sw)
    f_ba[..., 1] *= h / float(sh)
    return f_ab, f_ba


def gpu_warp_frame(img_t: Any, disp_xy_t: Any, base_grid_xy: Any) -> Any:
    import torch
    import torch.nn.functional as F

    _, _, h, w = img_t.shape
    sample_xy = base_grid_xy + disp_xy_t
    norm_x = 2.0 * sample_xy[..., 0] / max(1, w - 1) - 1.0
    norm_y = 2.0 * sample_xy[..., 1] / max(1, h - 1) - 1.0
    grid = torch.stack([norm_x, norm_y], dim=-1)
    return F.grid_sample(img_t, grid, mode="bilinear", padding_mode="border", align_corners=True)


def optical_flow_seam_lock_window(anchor_rgb: np.ndarray, window_frames: np.ndarray, device: Any) -> np.ndarray:
    """
    Bidirectional optical-flow seam lock with forward-backward consistency gating:
      - out[0] == anchor_rgb bit-identically
      - out[1..K-1] smoothly C1-cosine morphs pose & lighting onto the original motion trajectory.
    """
    import torch

    k_len, h, w, _ = window_frames.shape
    out = window_frames.copy()
    out[0] = anchor_rgb.copy()
    if k_len <= 1:
        return out

    max_disp = max(24.0, 0.045 * max(w, h))
    with torch.no_grad():
        yy, xx = torch.meshgrid(
            torch.arange(h, device=device, dtype=torch.float32),
            torch.arange(w, device=device, dtype=torch.float32),
            indexing="ij",
        )
        base_grid = torch.stack([xx, yy], dim=-1).unsqueeze(0)
        anchor_t = torch.from_numpy(anchor_rgb.copy()).to(device=device, dtype=torch.float32).permute(2, 0, 1).unsqueeze(0)

        for k in range(1, k_len):
            alpha = 0.5 * (1.0 - math.cos(math.pi * float(k) / float(k_len)))
            fk_rgb = window_frames[k]
            flow_a_to_k, flow_k_to_a = compute_bidirectional_flow(anchor_rgb, fk_rgb, flow_scale=0.5)

            f_ak_t = torch.from_numpy(flow_a_to_k).to(device=device, dtype=torch.float32).unsqueeze(0)
            f_ka_t = torch.from_numpy(flow_k_to_a).to(device=device, dtype=torch.float32).unsqueeze(0)

            f_ka_at_ak = gpu_warp_frame(f_ka_t.permute(0, 3, 1, 2), f_ak_t, base_grid).permute(0, 2, 3, 1)
            fb_err_a = torch.linalg.vector_norm(f_ak_t + f_ka_at_ak, dim=-1, keepdim=True)
            mag_a = torch.linalg.vector_norm(f_ak_t, dim=-1, keepdim=True)
            conf_a = torch.exp(-((fb_err_a / 6.0) ** 2)) * torch.exp(-((mag_a / max_disp) ** 2))

            f_ak_at_ka = gpu_warp_frame(f_ak_t.permute(0, 3, 1, 2), f_ka_t, base_grid).permute(0, 2, 3, 1)
            fb_err_k = torch.linalg.vector_norm(f_ka_t + f_ak_at_ka, dim=-1, keepdim=True)
            mag_k = torch.linalg.vector_norm(f_ka_t, dim=-1, keepdim=True)
            conf_k = torch.exp(-((fb_err_k / 6.0) ** 2)) * torch.exp(-((mag_k / max_disp) ** 2))

            fk_t = torch.from_numpy(fk_rgb.copy()).to(device=device, dtype=torch.float32).permute(2, 0, 1).unsqueeze(0)
            anchor_warped = gpu_warp_frame(anchor_t, (alpha * conf_k) * f_ka_t, base_grid)
            fk_warped = gpu_warp_frame(fk_t, ((1.0 - alpha) * conf_a) * f_ak_t, base_grid)

            blended = (1.0 - alpha) * anchor_warped + alpha * fk_warped
            out[k] = blended.squeeze(0).permute(1, 2, 0).round().clamp(0.0, 255.0).to(torch.uint8).cpu().numpy()

    return out


def build_locked_2k_poster(
    still_2k_rgb: np.ndarray,
    decoded_dive_frame0_rgb: np.ndarray,
    poster_w: int,
    poster_h: int,
    webp_quality: int,
    out_webp: Path,
    device: Any,
) -> float:
    dive0_2k = gpu_resize_and_cas(
        decoded_dive_frame0_rgb[None, ...],
        target_w=poster_w,
        target_h=poster_h,
        cas_strength=0.18,
        device=device,
        batch_size=1,
    )[0]

    if compute_psnr_arrays(still_2k_rgb, dive0_2k) >= 42.5:
        poster_arr = still_2k_rgb
    else:
        vid_h, vid_w, _ = decoded_dive_frame0_rgb.shape
        still_down = np.asarray(
            Image.fromarray(still_2k_rgb).resize((vid_w, vid_h), Image.Resampling.LANCZOS), dtype=np.float32
        )
        still_reup = np.asarray(
            Image.fromarray(still_down.clip(0, 255).astype(np.uint8)).resize((poster_w, poster_h), Image.Resampling.BICUBIC),
            dtype=np.float32,
        )
        hf_detail = still_2k_rgb.astype(np.float32) - still_reup
        diff_mask = np.mean(np.abs(still_reup - dive0_2k.astype(np.float32)), axis=-1, keepdims=True)
        detail_gate = np.exp(-((diff_mask / 14.0) ** 2))
        poster_arr = np.clip(dive0_2k.astype(np.float32) + detail_gate * hf_detail, 0.0, 255.0).round().astype(np.uint8)

    out_webp.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(poster_arr, mode="RGB").save(out_webp, format="WEBP", quality=webp_quality, method=6)

    webp_decoded = np.asarray(
        Image.open(out_webp).convert("RGB").resize(
            (decoded_dive_frame0_rgb.shape[1], decoded_dive_frame0_rgb.shape[0]), Image.Resampling.LANCZOS
        ),
        dtype=np.uint8,
    )
    return compute_psnr_arrays(webp_decoded, decoded_dive_frame0_rgb)


def render_seam_audit_sheet(
    rows: list[tuple[str, np.ndarray, str, np.ndarray, float]],
    out_png: Path,
    thumb_w: int,
    thumb_h: int,
    title: str,
) -> None:
    pad = 16
    header_h = 54
    cols_w = thumb_w * 3 + pad * 4
    total_h = header_h + len(rows) * (thumb_h + pad) + pad

    sheet = Image.new("RGB", (cols_w, total_h), (8, 10, 15))
    draw = ImageDraw.Draw(sheet)
    min_psnr = min((r[4] for r in rows), default=0.0)
    draw.rectangle([0, 0, cols_w, header_h], fill=(15, 20, 30))
    draw.text((pad, 18), f"{title}  |  Checks: {len(rows)}  |  Min PSNR: {min_psnr:.2f} dB (Gate >= 40.0 dB)", fill=(242, 184, 87))

    for idx, (lbl_a, arr_a, lbl_b, arr_b, score_db) in enumerate(rows):
        y = header_h + pad + idx * (thumb_h + pad)
        im_a = Image.fromarray(arr_a, mode="RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        im_b = Image.fromarray(arr_b, mode="RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        diff_amp = np.clip(np.abs(arr_a.astype(np.int16) - arr_b.astype(np.int16)) * 8, 0, 255).astype(np.uint8)
        im_diff = Image.fromarray(diff_amp, mode="RGB").resize((thumb_w, thumb_h), Image.Resampling.NEAREST)

        x1, x2, x3 = pad, pad * 2 + thumb_w, pad * 3 + thumb_w * 2
        sheet.paste(im_a, (x1, y))
        sheet.paste(im_b, (x2, y))
        sheet.paste(im_diff, (x3, y))

        badge_color = (22, 110, 62) if score_db >= 40.0 else (180, 45, 36)
        draw.rectangle([x1 + 6, y + 6, x1 + 235, y + 26], fill=(12, 16, 24))
        draw.text((x1 + 10, y + 9), lbl_a, fill=(235, 240, 248))
        draw.rectangle([x2 + 6, y + 6, x2 + 235, y + 26], fill=(12, 16, 24))
        draw.text((x2 + 10, y + 9), lbl_b, fill=(235, 240, 248))
        draw.rectangle([x3 + 6, y + 6, x3 + 255, y + 26], fill=badge_color)
        draw.text((x3 + 10, y + 9), f"8x Diff | PSNR: {score_db:.2f} dB [{'PASS' if score_db >= 40.0 else 'WARN'}]", fill=(255, 255, 255))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_png, format="PNG", compress_level=4)


def master_chain_variant(
    project_title: str,
    n_scenes: int,
    has_connectors: bool,
    still_only_set: set[int],
    variant_label: str,
    suffix: str,
    vid_w: int,
    vid_h: int,
    poster_w: int,
    poster_h: int,
    crf: int,
    gop: int,
    webp_q: int,
    cas_strength: float,
    seam_window: int,
    stills_dir: Path,
    dives_dir: Path,
    conns_dir: Path,
    out_dir: Path,
    audit_png_name: str,
    device: Any,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
) -> dict[str, Any]:
    print(f"\n============================================================", flush=True)
    print(f"MASTERING {variant_label.upper()} (N={n_scenes} | {vid_w}x{vid_h} CRF={crf} GOP={gop} | connectors={has_connectors})", flush=True)
    print(f"============================================================", flush=True)

    dive_frames_list: list[np.ndarray | None] = []
    dive_fps_list: list[str] = []
    still_2k_list: list[np.ndarray] = []
    still_vid_list: list[np.ndarray] = []

    for i in range(n_scenes):
        still_2k = np.asarray(
            Image.open(stills_dir / f"still_{i}{suffix}.png").convert("RGB").resize((poster_w, poster_h), Image.Resampling.LANCZOS),
            dtype=np.uint8,
        )
        still_vid = gpu_resize_and_cas(still_2k[None, ...], vid_w, vid_h, 0.0, device, batch_size=1)[0]
        still_2k_list.append(still_2k)
        still_vid_list.append(still_vid)

        if i in still_only_set:
            dive_frames_list.append(None)
            dive_fps_list.append("24/1")
            continue

        raw_frames, fps = decode_video_rgb(dives_dir / f"dive_{i}{suffix}.mp4", ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)
        master_frames = gpu_resize_and_cas(raw_frames, vid_w, vid_h, cas_strength, device)

        k_dive = min(7, master_frames.shape[0] // 4)
        if compute_psnr_arrays(still_vid, master_frames[0]) >= 20.0 and k_dive >= 3:
            master_frames[:k_dive] = optical_flow_seam_lock_window(still_vid, master_frames[:k_dive], device)

        dive_frames_list.append(master_frames)
        dive_fps_list.append(fps)

    decoded_dive_first: dict[int, np.ndarray] = {}
    decoded_dive_last: dict[int, np.ndarray] = {}
    poster_psnrs: dict[str, float] = {}
    seam_scores: dict[str, dict[str, float]] = {}
    audit_rows: list[tuple[str, np.ndarray, str, np.ndarray, float]] = []

    # Encode dives (or static 2K posters for still-only beats)
    if has_connectors:
        for i in range(n_scenes):
            poster_out = out_dir / f"poster_{i}{suffix}.webp"
            if i in still_only_set or dive_frames_list[i] is None:
                p_psnr = build_locked_2k_poster(still_2k_list[i], still_vid_list[i], poster_w, poster_h, webp_q, poster_out, device)
                webp_at_vid = np.asarray(Image.open(poster_out).convert("RGB").resize((vid_w, vid_h), Image.Resampling.LANCZOS), dtype=np.uint8)
                decoded_dive_first[i] = webp_at_vid
                decoded_dive_last[i] = webp_at_vid
                poster_psnrs[f"poster_{i}{suffix}[still_only]"] = round(p_psnr, 2)
                print(f"  [STILL {i}] {poster_out.name} (2K static beat, no dive MP4) | PSNR = {p_psnr:.2f} dB", flush=True)
                continue

            dive_out = out_dir / f"dive_{i}{suffix}.mp4"
            encode_video_rgb(dive_frames_list[i], dive_fps_list[i], dive_out, crf, gop, True, ffmpeg_bin=ffmpeg_bin)
            d_first, d_last, nf = decode_boundary_frames_rgb(dive_out, ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)
            decoded_dive_first[i] = d_first
            decoded_dive_last[i] = d_last

            p_psnr = build_locked_2k_poster(still_2k_list[i], d_first, poster_w, poster_h, webp_q, poster_out, device)
            poster_psnrs[f"poster_{i}{suffix}->dive_{i}{suffix}[0]"] = round(p_psnr, 2)
            webp_at_vid = np.asarray(Image.open(poster_out).convert("RGB").resize((vid_w, vid_h), Image.Resampling.LANCZOS), dtype=np.uint8)
            audit_rows.append((f"poster_{i}{suffix}.webp", webp_at_vid, f"dive_{i}{suffix}.mp4 [0]", d_first, p_psnr))
            print(f"  [DIVE {i}] {dive_out.name} ({nf}f) | Poster->Frame0 PSNR = {p_psnr:.2f} dB", flush=True)

        for i in range(n_scenes - 1):
            conn_out = out_dir / f"conn_{i}{suffix}.mp4"
            raw_frames, fps = decode_video_rgb(conns_dir / f"conn_{i}{suffix}.mp4", ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)
            master_frames = gpu_resize_and_cas(raw_frames, vid_w, vid_h, cas_strength, device)

            anchor_start = decoded_dive_last[i]
            anchor_end = decoded_dive_first[i + 1]
            raw_p_start = compute_psnr_arrays(anchor_start, master_frames[0])
            raw_p_end = compute_psnr_arrays(master_frames[-1], anchor_end)

            k_win = min(seam_window, master_frames.shape[0] // 3)
            master_frames[:k_win] = optical_flow_seam_lock_window(anchor_start, master_frames[:k_win], device)
            rev_tail = master_frames[-k_win:][::-1].copy()
            master_frames[-k_win:] = optical_flow_seam_lock_window(anchor_end, rev_tail, device)[::-1].copy()

            encode_video_rgb(master_frames, fps, conn_out, crf, gop, True, ffmpeg_bin=ffmpeg_bin)
            c_first, c_last, nf = decode_boundary_frames_rgb(conn_out, ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)
            p_start = compute_psnr_arrays(anchor_start, c_first)
            p_end = compute_psnr_arrays(c_last, anchor_end)

            if min(p_start, p_end) < 40.5:
                encode_video_rgb(master_frames, fps, conn_out, max(12, crf - 4), gop, True, ffmpeg_bin=ffmpeg_bin)
                c_first, c_last, nf = decode_boundary_frames_rgb(conn_out, ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)
                p_start = compute_psnr_arrays(anchor_start, c_first)
                p_end = compute_psnr_arrays(c_last, anchor_end)

            seam_scores[f"seam_{i}A_dive{i}_to_conn{i}"] = {"raw_psnr_db": round(raw_p_start, 2), "mastered_psnr_db": round(p_start, 2)}
            seam_scores[f"seam_{i}B_conn{i}_to_dive{i + 1}"] = {"raw_psnr_db": round(raw_p_end, 2), "mastered_psnr_db": round(p_end, 2)}
            audit_rows.append((f"dive_{i}{suffix}.mp4 [END]", anchor_start, f"conn_{i}{suffix}.mp4 [0]", c_first, p_start))
            audit_rows.append((f"conn_{i}{suffix}.mp4 [END]", c_last, f"dive_{i + 1}{suffix}.mp4 [0]", anchor_end, p_end))
            print(f"  [CONN {i}] {conn_out.name} ({nf}f) | {i}A: {raw_p_start:.1f}->{p_start:.2f} dB | {i}B: {raw_p_end:.1f}->{p_end:.2f} dB", flush=True)
    else:
        # Connector-less Architectures (C, A, A2): encode backwards so dive_i[-K:] locks onto exact post-codec dive_{i+1}[0]!
        for i in range(n_scenes - 1, -1, -1):
            if i in still_only_set or dive_frames_list[i] is None:
                poster_out = out_dir / f"poster_{i}{suffix}.webp"
                build_locked_2k_poster(still_2k_list[i], still_vid_list[i], poster_w, poster_h, webp_q, poster_out, device)
                webp_at_vid = np.asarray(Image.open(poster_out).convert("RGB").resize((vid_w, vid_h), Image.Resampling.LANCZOS), dtype=np.uint8)
                decoded_dive_first[i] = webp_at_vid
                decoded_dive_last[i] = webp_at_vid
                continue

            mf = dive_frames_list[i]
            raw_tail_psnr = 100.0
            if i < n_scenes - 1:
                anchor_next = decoded_dive_first[i + 1]
                raw_tail_psnr = compute_psnr_arrays(mf[-1], anchor_next)
                k_win = min(seam_window, mf.shape[0] // 3)
                rev_tail = mf[-k_win:][::-1].copy()
                mf[-k_win:] = optical_flow_seam_lock_window(anchor_next, rev_tail, device)[::-1].copy()

            dive_out = out_dir / f"dive_{i}{suffix}.mp4"
            encode_video_rgb(mf, dive_fps_list[i], dive_out, crf, gop, True, ffmpeg_bin=ffmpeg_bin)
            d_first, d_last, _ = decode_boundary_frames_rgb(dive_out, ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)
            if i < n_scenes - 1 and compute_psnr_arrays(d_last, decoded_dive_first[i + 1]) < 40.5:
                encode_video_rgb(mf, dive_fps_list[i], dive_out, max(12, crf - 4), gop, True, ffmpeg_bin=ffmpeg_bin)
                d_first, d_last, _ = decode_boundary_frames_rgb(dive_out, ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)

            decoded_dive_first[i] = d_first
            decoded_dive_last[i] = d_last
            if i < n_scenes - 1:
                p_end = compute_psnr_arrays(d_last, decoded_dive_first[i + 1])
                seam_scores[f"seam_{i}_dive{i}_to_dive{i + 1}"] = {
                    "raw_psnr_db": round(raw_tail_psnr, 2),
                    "mastered_psnr_db": round(p_end, 2),
                }

        for i in range(n_scenes):
            if i in still_only_set:
                poster_psnrs[f"poster_{i}{suffix}[still_only]"] = 100.0
                print(f"  [STILL {i}] poster_{i}{suffix}.webp (2K static beat)", flush=True)
                continue
            poster_out = out_dir / f"poster_{i}{suffix}.webp"
            d_first = decoded_dive_first[i]
            p_psnr = build_locked_2k_poster(still_2k_list[i], d_first, poster_w, poster_h, webp_q, poster_out, device)
            poster_psnrs[f"poster_{i}{suffix}->dive_{i}{suffix}[0]"] = round(p_psnr, 2)
            webp_at_vid = np.asarray(Image.open(poster_out).convert("RGB").resize((vid_w, vid_h), Image.Resampling.LANCZOS), dtype=np.uint8)
            audit_rows.append((f"poster_{i}{suffix}.webp", webp_at_vid, f"dive_{i}{suffix}.mp4 [0]", d_first, p_psnr))
            if i < n_scenes - 1:
                p_end = seam_scores[f"seam_{i}_dive{i}_to_dive{i + 1}"]["mastered_psnr_db"]
                audit_rows.append((f"dive_{i}{suffix}.mp4 [END]", decoded_dive_last[i], f"scene_{i + 1}{suffix} [0]", decoded_dive_first[i + 1], p_end))
                print(f"  [LEG {i}] dive_{i}{suffix}.mp4 | Poster PSNR={p_psnr:.2f} dB | Seam->{i+1} PSNR={p_end:.2f} dB", flush=True)
            else:
                print(f"  [LEG {i}] dive_{i}{suffix}.mp4 | Poster PSNR={p_psnr:.2f} dB", flush=True)

    tw, th = (480, 270) if vid_w >= vid_h else (252, 448)
    audit_path = out_dir / audit_png_name
    render_seam_audit_sheet(audit_rows, audit_path, tw, th, f"{project_title.upper()} — {variant_label.upper()} SEAM AUDIT")
    all_psnrs = [r[4] for r in audit_rows]
    min_psnr = float(min(all_psnrs))
    mean_psnr = float(sum(all_psnrs) / len(all_psnrs))
    print(f"  [AUDIT] {audit_path.name} | Min PSNR = {min_psnr:.2f} dB | Mean PSNR = {mean_psnr:.2f} dB", flush=True)
    if min_psnr < 40.0:
        raise RuntimeError(f"{variant_label} seam audit failed 40.0 dB gate (min={min_psnr:.2f} dB)")

    return {
        "video_resolution": [vid_w, vid_h],
        "poster_resolution": [poster_w, poster_h],
        "crf": crf,
        "gop": gop,
        "min_psnr_db": round(min_psnr, 2),
        "mean_psnr_db": round(mean_psnr, 2),
        "poster_to_dive0_psnr_db": poster_psnrs,
        "video_seams_psnr_db": seam_scores,
    }


def execute_mastering_worker(
    work_root: Path,
    out_dir: Path,
    require_cuda: bool = True,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
) -> dict[str, Any]:
    import cv2
    import torch

    t0 = time.time()
    has_cuda = torch.cuda.is_available()
    if require_cuda and not has_cuda:
        raise RuntimeError("CUDA GPU is required on Colab worker, but torch.cuda.is_available() is False!")
    device = torch.device("cuda:0" if has_cuda else "cpu")
    gpu_name = torch.cuda.get_device_name(0) if has_cuda else "CPU"
    print(f"=== MASTERING WORKER ({gpu_name} | Torch {torch.__version__} | OpenCV {cv2.__version__}) ===", flush=True)

    meta_path = work_root / "chain_meta.json"
    meta = json.load(open(meta_path, "r", encoding="utf-8")) if meta_path.is_file() else {}
    stills_dir = work_root / "stills_norm"
    dives_dir = work_root / "dives_raw"
    conns_dir = work_root / "connectors_raw"

    desktop_stills_count = sum(1 for p in stills_dir.iterdir() if re.match(r"^still_\d+\.png$", p.name))
    n_scenes = int(meta.get("scene_count") or desktop_stills_count)
    still_only_set = set(int(x) for x in (meta.get("still_only_indices") or []))
    has_connectors = bool(meta["has_connectors"]) if "has_connectors" in meta else (conns_dir / "conn_0.mp4").is_file()
    include_mobile = bool(meta["include_mobile"]) if "include_mobile" in meta else (stills_dir / "still_0-m.png").is_file()
    project_title = meta.get("project", "SCROLL-WORLD-GEMINI")

    out_dir.mkdir(parents=True, exist_ok=True)
    desktop_report = master_chain_variant(
        project_title=project_title,
        n_scenes=n_scenes,
        has_connectors=has_connectors,
        still_only_set=still_only_set,
        variant_label="desktop_16x9",
        suffix="",
        vid_w=1920,
        vid_h=1080,
        poster_w=2560,
        poster_h=1440,
        crf=18,
        gop=8,
        webp_q=88,
        cas_strength=0.30,
        seam_window=9,
        stills_dir=stills_dir,
        dives_dir=dives_dir,
        conns_dir=conns_dir,
        out_dir=out_dir,
        audit_png_name="seam_audit_desktop.png",
        device=device,
        ffmpeg_bin=ffmpeg_bin,
        ffprobe_bin=ffprobe_bin,
    )

    mobile_report = None
    if include_mobile:
        mobile_report = master_chain_variant(
            project_title=project_title,
            n_scenes=n_scenes,
            has_connectors=has_connectors,
            still_only_set=still_only_set,
            variant_label="mobile_9x16",
            suffix="-m",
            vid_w=720,
            vid_h=1280,
            poster_w=1080,
            poster_h=1920,
            crf=21,
            gop=4,
            webp_q=86,
            cas_strength=0.24,
            seam_window=9,
            stills_dir=stills_dir,
            dives_dir=dives_dir,
            conns_dir=conns_dir,
            out_dir=out_dir,
            audit_png_name="seam_audit_mobile.png",
            device=device,
            ffmpeg_bin=ffmpeg_bin,
            ffprobe_bin=ffprobe_bin,
        )

    files_manifest = {}
    total_bytes = 0
    for fpath in sorted(out_dir.iterdir()):
        if fpath.is_file() and fpath.name != "manifest.json":
            sz = fpath.stat().st_size
            total_bytes += sz
            files_manifest[fpath.name] = {"bytes": sz, "sha256": sha256_file(fpath)}

    manifest = {
        "project": project_title,
        "architecture": meta.get("architecture", "B" if has_connectors else "C"),
        "scene_count": n_scenes,
        "has_connectors": has_connectors,
        "include_mobile": include_mobile,
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "gpu": gpu_name,
        "torch_version": torch.__version__,
        "opencv_version": cv2.__version__,
        "elapsed_seconds": round(time.time() - t0, 2),
        "total_bytes": total_bytes,
        "desktop": desktop_report,
        "mobile": mobile_report,
        "files": files_manifest,
    }
    with open(out_dir / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest


def run_remote_colab_worker(remote_work: Path, bundle_tar: Path, out_bundle_tar: Path) -> None:
    remote_work.mkdir(parents=True, exist_ok=True)
    if bundle_tar.is_file():
        with tarfile.open(bundle_tar, "r") as tf:
            try:
                tf.extractall(remote_work, filter="data")
            except TypeError:
                tf.extractall(remote_work)

    out_dir = remote_work / "mastered"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    execute_mastering_worker(remote_work, out_dir, require_cuda=True)

    with tarfile.open(out_bundle_tar, "w") as tf:
        for fpath in sorted(out_dir.iterdir()):
            if fpath.is_file():
                tf.add(fpath, arcname=fpath.name)


# ==============================================================================
# LOCAL ORCHESTRATOR (Drives Colab GPU CLI + Verifies Mastered Output Assets)
# ==============================================================================


def load_chain_meta(work_dir: Path, spec_path: str | None, no_mobile_flag: bool) -> dict[str, Any]:
    meta_file = work_dir / "chain_meta.json"
    if meta_file.is_file():
        meta = json.load(open(meta_file, "r", encoding="utf-8"))
    elif spec_path and os.path.isfile(spec_path):
        spec = json.load(open(spec_path, "r", encoding="utf-8"))
        arch = (spec.get("architecture") or "B").upper()
        scenes = sorted(spec.get("scenes", []), key=lambda x: int(x.get("index", 0)))
        still_only = [
            i for i, sc in enumerate(scenes)
            if str(sc.get("mode", "")).strip().lower() in ("still", "static", "poster")
            or sc.get("dive") is False or sc.get("skipDive") is True
        ]
        meta = {
            "project": spec.get("project", "scroll-world-gemini"),
            "architecture": arch,
            "scene_count": len(scenes),
            "has_connectors": arch == "B",
            "include_mobile": bool(spec.get("mobile", True)),
            "still_only_indices": still_only,
        }
    else:
        stills = [p for p in (work_dir / "stills_norm").iterdir() if re.match(r"^still_\d+\.png$", p.name)]
        n_sc = len(stills)
        still_only = [i for i in range(n_sc) if not (work_dir / "dives_raw" / f"dive_{i}.mp4").is_file()]
        meta = {
            "project": "scroll-world-gemini",
            "architecture": "B" if (work_dir / "connectors_raw" / "conn_0.mp4").is_file() else "C",
            "scene_count": n_sc,
            "has_connectors": (work_dir / "connectors_raw" / "conn_0.mp4").is_file(),
            "include_mobile": (work_dir / "stills_norm" / "still_0-m.png").is_file(),
            "still_only_indices": still_only,
        }
    if no_mobile_flag:
        meta["include_mobile"] = False
    with open(meta_file, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    return meta


def expected_raw_inputs(
    work_dir: Path,
    n_scenes: int,
    has_connectors: bool,
    include_mobile: bool,
    still_only_set: set[int],
) -> list[tuple[Path, str]]:
    items: list[tuple[Path, str]] = [(work_dir / "chain_meta.json", "chain_meta.json")]
    suffixes = [""] + (["-m"] if include_mobile else [])
    for i in range(n_scenes):
        for sfx in suffixes:
            items.append((work_dir / "stills_norm" / f"still_{i}{sfx}.png", f"stills_norm/still_{i}{sfx}.png"))
            if i not in still_only_set:
                items.append((work_dir / "dives_raw" / f"dive_{i}{sfx}.mp4", f"dives_raw/dive_{i}{sfx}.mp4"))
    if has_connectors:
        for i in range(n_scenes - 1):
            for sfx in suffixes:
                items.append((work_dir / "connectors_raw" / f"conn_{i}{sfx}.mp4", f"connectors_raw/conn_{i}{sfx}.mp4"))
    return items


def verify_local_assets(
    out_dir: Path,
    ffprobe_bin: str,
    n_scenes: int,
    has_connectors: bool,
    include_mobile: bool,
    still_only_set: set[int],
) -> None:
    manifest_p = out_dir / "manifest.json"
    if not manifest_p.is_file():
        raise RuntimeError(f"Missing manifest.json in {out_dir}")
    manifest = json.load(open(manifest_p, "r", encoding="utf-8"))

    if float(manifest["desktop"]["min_psnr_db"]) < 40.0:
        raise RuntimeError(f"Desktop min PSNR {manifest['desktop']['min_psnr_db']} < 40.0 dB")
    if include_mobile and float(manifest["mobile"]["min_psnr_db"]) < 40.0:
        raise RuntimeError(f"Mobile min PSNR {manifest['mobile']['min_psnr_db']} < 40.0 dB")

    exp: dict[str, tuple[str, int, int]] = {}
    for i in range(n_scenes):
        exp[f"poster_{i}.webp"] = ("image", 2560, 1440)
        if i not in still_only_set:
            exp[f"dive_{i}.mp4"] = ("video", 1920, 1080)
        if include_mobile:
            exp[f"poster_{i}-m.webp"] = ("image", 1080, 1920)
            if i not in still_only_set:
                exp[f"dive_{i}-m.mp4"] = ("video", 720, 1280)
    if has_connectors:
        for i in range(n_scenes - 1):
            exp[f"conn_{i}.mp4"] = ("video", 1920, 1080)
            if include_mobile:
                exp[f"conn_{i}-m.mp4"] = ("video", 720, 1280)

    for fname, (kind, exp_w, exp_h) in exp.items():
        fpath = out_dir / fname
        if not fpath.is_file() or fpath.stat().st_size < 4_000:
            raise RuntimeError(f"Missing or empty mastered asset: {fpath}")
        if kind == "image":
            with Image.open(fpath) as im:
                if im.size != (exp_w, exp_h):
                    raise RuntimeError(f"Image {fname} size {im.size} != {(exp_w, exp_h)}")
        else:
            res = subprocess.run(
                [ffprobe_bin, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name,pix_fmt", "-of", "json", str(fpath)],
                capture_output=True, text=True, check=True,
            )
            st = json.loads(res.stdout)["streams"][0]
            if (int(st["width"]), int(st["height"])) != (exp_w, exp_h):
                raise RuntimeError(f"Video {fname} size {st['width']}x{st['height']} != {exp_w}x{exp_h}")
            if st.get("codec_name") != "h264" or st.get("pix_fmt") != "yuv420p":
                raise RuntimeError(f"Video {fname} invalid codec/pix_fmt: {st}")

    print(
        f"[VERIFIED] All {len(exp)} mastered media files + audit sheets verified in {out_dir}!\n"
        f"  Desktop min PSNR: {manifest['desktop']['min_psnr_db']} dB"
        + (f" | Mobile min PSNR: {manifest['mobile']['min_psnr_db']} dB" if include_mobile else ""),
        flush=True,
    )


def run_colab_cmd(colab_bin: str, colab_cfg: Path, sub_args: list[str], stdin_text: str | None = None) -> None:
    cmd = [colab_bin, "--config", str(colab_cfg), *sub_args]
    proc = subprocess.run(cmd, input=stdin_text, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Colab command failed (rc={proc.returncode}): {' '.join(cmd)}")


def run_local_orchestrator(args: argparse.Namespace) -> None:
    work_dir = Path(args.work_dir).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    ffprobe_bin = resolve_binary(args.ffprobe_bin, "FFPROBE_BIN", ["ffprobe", "ffprobe.exe"], [])

    meta = load_chain_meta(work_dir, args.spec, args.no_mobile)
    n_scenes = int(meta["scene_count"])
    has_connectors = bool(meta["has_connectors"])
    include_mobile = bool(meta["include_mobile"])
    still_only_set = set(int(x) for x in (meta.get("still_only_indices") or []))

    raw_items = expected_raw_inputs(work_dir, n_scenes, has_connectors, include_mobile, still_only_set)
    missing = [str(p) for p, _ in raw_items if not p.is_file()]
    if missing:
        raise FileNotFoundError(f"Refusing to start mastering — {len(missing)} raw inputs missing (first 5: {missing[:5]})")

    if args.local:
        ffmpeg_bin = resolve_binary(args.ffmpeg_bin, "FFMPEG_BIN", ["ffmpeg", "ffmpeg.exe"], [])
        execute_mastering_worker(work_dir, out_dir, require_cuda=False, ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)
        verify_local_assets(out_dir, ffprobe_bin, n_scenes, has_connectors, include_mobile, still_only_set)
        return

    colab_bin = resolve_binary(args.colab_bin, "COLAB_BIN", ["colab", "colab.exe"], default_colab_candidates())
    colab_cfg = Path(args.colab_config or (work_dir / "colab_master_session.json")).resolve()
    colab_cfg.parent.mkdir(parents=True, exist_ok=True)

    upload_tar = work_dir / "upload_bundle.tar"
    download_tar = work_dir / "mastered_bundle.tar"
    print(f"Packing {len(raw_items)} raw inputs -> {upload_tar}...", flush=True)
    with tarfile.open(upload_tar, "w") as tf:
        for local_p, arc_name in raw_items:
            tf.add(local_p, arcname=arc_name)
    print(f"Upload bundle ready ({upload_tar.stat().st_size / 1e6:.2f} MB).", flush=True)

    session_name = f"sw-gemini-gpu-{int(time.time()) % 100000}"
    session_created = False
    try:
        gpu_candidates = [args.gpu] + ([g for g in ("L4", "T4") if g != args.gpu])
        for gpu_tier in gpu_candidates:
            try:
                print(f"Allocating Colab GPU session '{session_name}' (--gpu {gpu_tier})...", flush=True)
                run_colab_cmd(colab_bin, colab_cfg, ["new", "-s", session_name, "--gpu", gpu_tier])
                session_created = True
                break
            except Exception as exc:
                print(f"[WARN] GPU {gpu_tier} allocation failed: {exc}", flush=True)
        if not session_created:
            raise RuntimeError(f"Could not allocate Colab GPU session (tried {gpu_candidates}).")

        this_script = Path(__file__).resolve()
        print("Uploading raw bundle + GPU mastering script to Colab VM...", flush=True)
        run_colab_cmd(colab_bin, colab_cfg, ["upload", "-s", session_name, str(upload_tar), "/content/upload_bundle.tar"])
        run_colab_cmd(colab_bin, colab_cfg, ["upload", "-s", session_name, str(this_script), "/content/colab_gpu_master.py"])

        print("Executing GPU Optical-Flow Seam-Locking & High-Res Mastering on Colab...", flush=True)
        remote_code = (
            "import subprocess, sys\n"
            "p = subprocess.Popen(\n"
            "    [sys.executable, '-u', '/content/colab_gpu_master.py', '--remote-worker',\n"
            "     '--remote-work', '/content/work',\n"
            "     '--remote-in-tar', '/content/upload_bundle.tar',\n"
            "     '--remote-out-tar', '/content/mastered_bundle.tar'],\n"
            "    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1\n"
            ")\n"
            "for line in p.stdout:\n"
            "    print(line, end='', flush=True)\n"
            "rc = p.wait()\n"
            "if rc != 0:\n"
            "    raise SystemExit(rc)\n"
        )
        run_colab_cmd(colab_bin, colab_cfg, ["exec", "-s", session_name, "--timeout", "0"], stdin_text=remote_code)

        if download_tar.exists():
            download_tar.unlink()
        print(f"Downloading mastered bundle -> {download_tar}...", flush=True)
        run_colab_cmd(colab_bin, colab_cfg, ["download", "-s", session_name, "/content/mastered_bundle.tar", str(download_tar)])
    finally:
        if session_created:
            print(f"Stopping Colab GPU session '{session_name}' to release compute units...", flush=True)
            subprocess.run([colab_bin, "--config", str(colab_cfg), "stop", "-s", session_name])

    with tarfile.open(download_tar, "r") as tf:
        try:
            tf.extractall(out_dir, filter="data")
        except TypeError:
            tf.extractall(out_dir)

    verify_local_assets(out_dir, ffprobe_bin, n_scenes, has_connectors, include_mobile, still_only_set)


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Colab GPU Optical-Flow Seam-Locking & High-Res Mastering Pipeline")
    p.add_argument("--remote-worker", action="store_true", help="Internal flag: execute on remote Colab GPU VM")
    p.add_argument("--remote-work", default="/content/work")
    p.add_argument("--remote-in-tar", default="/content/upload_bundle.tar")
    p.add_argument("--remote-out-tar", default="/content/mastered_bundle.tar")
    p.add_argument("--spec", help="Optional path to scroll_world_spec.json")
    p.add_argument("--work-dir", default="./world_work", help="Working directory produced by world_chain.py")
    p.add_argument("--out-dir", default="./public/assets/world", help="Destination directory for mastered web assets")
    p.add_argument("--no-mobile", action="store_true", help="Master desktop 16:9 chain only")
    p.add_argument("--local", action="store_true", help="Run mastering locally (CUDA or CPU) instead of Colab")
    p.add_argument("--colab-bin", help="Explicit path to colab CLI binary")
    p.add_argument("--colab-config", help="Path to isolated Colab session JSON")
    p.add_argument("--ffmpeg-bin", help="Explicit path to local ffmpeg")
    p.add_argument("--ffprobe-bin", help="Explicit path to local ffprobe")
    p.add_argument("--gpu", default="T4", help="Colab GPU accelerator (T4, L4, A100)")
    return p


if __name__ == "__main__":
    parsed = build_arg_parser().parse_args()
    if parsed.remote_worker:
        run_remote_colab_worker(Path(parsed.remote_work), Path(parsed.remote_in_tar), Path(parsed.remote_out_tar))
    else:
        run_local_orchestrator(parsed)
