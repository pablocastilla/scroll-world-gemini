#!/usr/bin/env python3
"""
world_chain.py — Multi-Architecture Seamless I2V Chain Generator (Gemini + Nano Banana 3)

Part of scroll-world-gemini (https://github.com/pablocastilla/scroll-world-gemini),
adapted and modernized from oso95/scroll-world.

Supports all 4 World Architectures for any N >= 2 scenes (Desktop 16:9 + optional Native 9:16 Mobile):
  - Architecture B (Archipelago Dives + Aerial Connectors):
      N parallel dives (-i still_i) -> ffmpeg actual first/last frame extraction -> N-1 parallel connectors (-i dive_i_last -i dive_{i+1}_first)
  - Architecture C (Parallel Full-Bleed Portal / Macro Walkthrough):
      N-1 parallel forward flights (-i still_i -i still_{i+1}) + finale hero dwell (-i still_{N-1}), zero connectors
  - Architecture A / A2 (Sequential Steadicam / Locked Isometric Continuous Landscape):
      Sequential forward legs where leg_0 uses -i still_0 and leg_i (i>0) uses -i leg_{i-1}_last.png, zero connectors
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps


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
    for candidate in extra_paths:
        if candidate.is_file():
            return str(candidate)
    raise FileNotFoundError(
        f"Could not locate required binary ({names[0]}). Put it on PATH or set ${env_var}."
    )


def default_gemini_candidates() -> list[Path]:
    home = Path.home()
    local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
    return [
        local_app / "Programs" / "gemini-api" / "gemini-api.exe",
        home / ".local" / "bin" / "gemini-api",
        home / ".local" / "bin" / "gemini-api.exe",
    ]


def parse_hex_rgb(hex_color: str, fallback: tuple[int, int, int] = (8, 10, 15)) -> tuple[int, int, int]:
    if not hex_color:
        return fallback
    s = hex_color.strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            return fallback
    return fallback


# Official Gemini Omni 1.2 Flash output token rates ($12.00 / 1M output tokens)
OMNI_1_2_TOKENS_PER_SEC: dict[str, int] = {
    "360p": 1931,
    "720p": 5792,
    "1080p": 8688,
    "4k": 17376,
}
OMNI_1_2_USD_PER_M_OUTPUT_TOKENS = 12.0


def parse_duration_seconds(dur: Any, default: float = 6.0) -> float:
    """Parse a duration value like '6s', '8', 6, or 8.0 into positive seconds."""
    if dur is None:
        return default
    if isinstance(dur, (int, float)):
        val = float(dur)
        return val if val > 0 else default
    s = str(dur).strip().lower().rstrip("s").strip()
    try:
        val = float(s)
        return val if val > 0 else default
    except ValueError:
        return default


def estimate_cost_usd(total_seconds: float, resolution: str) -> float:
    """Estimate Gemini Omni 1.2 Flash video output USD cost for a target resolution."""
    tok_per_sec = OMNI_1_2_TOKENS_PER_SEC.get(str(resolution).strip().lower(), 8688)
    return total_seconds * tok_per_sec * (OMNI_1_2_USD_PER_M_OUTPUT_TOKENS / 1_000_000.0)


def print_cost_estimate(
    spec: dict[str, Any],
    include_mobile: bool,
    desktop_res: str,
    mobile_res: str,
    default_dive_dur: str,
    default_conn_dur: str,
) -> None:
    """Print clip counts, durations, Free vs. Paid tier comparison, and selected USD estimate."""
    arch = spec["architecture"]
    scenes = spec["scenes"]
    connectors = spec.get("connectors", [])
    n_scenes = len(scenes)
    spec_dive_dur = spec.get("diveDuration")
    spec_conn_dur = spec.get("connDuration")

    active_scenes = [sc for sc in scenes if not is_still_only_scene(sc)]
    still_count = n_scenes - len(active_scenes)
    dive_secs = sum(
        parse_duration_seconds(resolve_duration(sc, spec_dive_dur, default_dive_dur), 6.0)
        for sc in active_scenes
    )

    conn_clips_per_variant = len(connectors) if arch == "B" else 0
    conn_secs = (
        sum(
            parse_duration_seconds(resolve_duration(c, spec_conn_dur, default_conn_dur), 5.0)
            for c in connectors
        )
        if arch == "B"
        else 0.0
    )

    desktop_clips = len(active_scenes) + conn_clips_per_variant
    desktop_secs = dive_secs + conn_secs
    mobile_clips = desktop_clips if include_mobile else 0
    mobile_secs = desktop_secs if include_mobile else 0.0
    total_clips = desktop_clips + mobile_clips
    total_secs = desktop_secs + mobile_secs

    selected_base_usd = estimate_cost_usd(desktop_secs, desktop_res) + (
        estimate_cost_usd(mobile_secs, mobile_res) if include_mobile else 0.0
    )
    selected_headroom_usd = selected_base_usd * 1.15

    print("=== SCROLL-WORLD-GEMINI COST ESTIMATE ===")
    print(f"Project:       {spec.get('project', 'scroll-world-gemini')}")
    print(f"Architecture:  {arch} | Scenes: {n_scenes} ({len(active_scenes)} video, {still_count} still-only)")
    print(f"Desktop (16:9): {desktop_clips} clips / {desktop_secs:.1f}s @ {desktop_res}")
    if include_mobile:
        print(f"Mobile  (9:16): {mobile_clips} clips / {mobile_secs:.1f}s @ {mobile_res}")
    else:
        print("Mobile  (9:16): disabled (--no-mobile)")
    print(f"Total Video:   {total_clips} clips / {total_secs:.1f}s")
    print("")
    print("Tier Comparison (Stills via Antigravity image-generator = $0 AI Studio):")
    print("  [Free A]  $0.00 AI Studio — 2K Stills Only (\"mode\": \"still\" / CSS Ken Burns / 3D)")
    print("  [Free B]  $0.00 AI Studio — Colab L4/A100 Open-Weights Video (uses Colab units; ~30-60m)")
    for tier_label, res_key in (
        ("Previz  ", "360p"),
        ("Economy ", "720p"),
        ("Flagship", "1080p"),
        ("Ultra   ", "4k"),
    ):
        rate_s = estimate_cost_usd(1.0, res_key)
        desk_usd = estimate_cost_usd(desktop_secs, res_key)
        both_usd = estimate_cost_usd(desktop_secs * 2.0, res_key)
        sel_secs = total_secs if include_mobile else desktop_secs
        sel_usd = estimate_cost_usd(sel_secs, res_key)
        print(
            f"  [{tier_label}] {res_key:<5} (~${rate_s:.3f}/s) | "
            f"Desktop-only: ~${desk_usd:.2f} | "
            f"Desktop+Mobile: ~${both_usd:.2f} | "
            f"Selected +15%: ~${sel_usd * 1.15:.2f}"
        )
    print("")
    if total_clips == 0:
        print("Selected Configuration: $0.00 AI Studio (all scenes are still-only)")
    else:
        res_desc = f"{desktop_res} desktop + {mobile_res} mobile" if include_mobile else f"{desktop_res} desktop-only"
        print(
            f"Selected Configuration ({res_desc}): "
            f"{total_clips} clips, {total_secs:.1f}s -> "
            f"~${selected_base_usd:.2f} USD base (~${selected_headroom_usd:.2f} USD w/ +15% reroll headroom)"
        )
    print("Note: Video billing uses GEMINI_API_KEY (Google AI Studio / GCP); check `gemini-api whoami`.")


def compute_psnr(img_a_path: Path, img_b_path: Path) -> float:
    im_a = Image.open(img_a_path).convert("RGB")
    im_b = Image.open(img_b_path).convert("RGB")
    if im_b.size != im_a.size:
        im_b = im_b.resize(im_a.size, Image.Resampling.LANCZOS)
    a = np.asarray(im_a, dtype=np.float64)
    b = np.asarray(im_b, dtype=np.float64)
    mse = float(np.mean((a - b) ** 2))
    if mse <= 1e-10:
        return 100.0
    return 10.0 * math.log10((255.0 ** 2) / mse)


def probe_video(ffprobe_bin: str, video_path: Path, count_frames: bool = False) -> dict[str, Any]:
    if not video_path.is_file() or video_path.stat().st_size < 32_000:
        return {"valid": False, "reason": "missing_or_too_small"}
    cmd = [ffprobe_bin, "-v", "error", "-select_streams", "v:0"]
    if count_frames:
        cmd.append("-count_frames")
    cmd.extend([
        "-show_entries",
        "stream=width,height,nb_frames,nb_read_frames,r_frame_rate,duration,codec_name",
        "-of",
        "json",
        str(video_path),
    ])
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return {"valid": False, "reason": res.stderr.strip()}
    try:
        streams = (json.loads(res.stdout).get("streams") or [])
        if not streams:
            return {"valid": False, "reason": "no_video_stream"}
        st = streams[0]
        width = int(st.get("width", 0))
        height = int(st.get("height", 0))
        nb_read = st.get("nb_read_frames")
        nb_hdr = st.get("nb_frames")
        frames = int(nb_read) if (nb_read and str(nb_read).isdigit()) else (
            int(nb_hdr) if (nb_hdr and str(nb_hdr).isdigit()) else 0
        )
        duration = float(st.get("duration") or 0.0)
        return {
            "valid": width > 0 and height > 0 and (frames >= 24 or duration >= 2.0),
            "width": width,
            "height": height,
            "frames": frames,
            "duration": duration,
            "r_frame_rate": st.get("r_frame_rate", "24/1"),
            "codec_name": st.get("codec_name", ""),
        }
    except Exception as exc:
        return {"valid": False, "reason": str(exc)}


def is_valid_clip(ffprobe_bin: str, video_path: Path, aspect: str) -> bool:
    info = probe_video(ffprobe_bin, video_path, count_frames=False)
    if not info.get("valid"):
        return False
    w, h = info["width"], info["height"]
    if aspect == "16:9" and w <= h:
        return False
    if aspect == "9:16" and h <= w:
        return False
    return True


def normalize_single_still(
    src_path: Path,
    dst_master: Path,
    dst_i2v: Path,
    target_master_size: tuple[int, int],
    target_i2v_size: tuple[int, int],
    bg_rgb: tuple[int, int, int],
    is_mobile: bool,
) -> dict[str, Any]:
    """
    Normalizes a Nano Banana 3 still to exact 16:9 (2560x1440 master / 1920x1080 I2V)
    or 9:16 (1080x1920 master & I2V) without geometric stretching.
    """
    im_raw = Image.open(src_path)
    src_w, src_h = im_raw.size
    tw, th = target_master_size
    target_ar = tw / th

    if im_raw.mode in ("RGBA", "LA") or (im_raw.mode == "P" and "transparency" in im_raw.info):
        rgba = im_raw.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (*bg_rgb, 255))
        im = Image.alpha_composite(bg, rgba).convert("RGB")
    else:
        im = im_raw.convert("RGB")

    src_ar = src_w / src_h
    rel_diff = abs(src_ar - target_ar) / target_ar
    centering = (0.5, 0.45) if is_mobile else (0.5, 0.5)

    if rel_diff <= 0.065:
        master = ImageOps.fit(im, (tw, th), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
        mode_used = "fit_exact"
    else:
        scale = min(tw / src_w, th / src_h) * (0.94 if is_mobile else 0.98)
        nw = max(1, int(round(src_w * scale)))
        nh = max(1, int(round(src_h * scale)))
        resized = im.resize((nw, nh), Image.Resampling.LANCZOS)

        arr = np.asarray(resized, dtype=np.float32)
        feather = max(12, int(round(min(nw, nh) * 0.035)))
        y_ramp = np.minimum(np.arange(nh), np.arange(nh)[::-1]).astype(np.float32)
        x_ramp = np.minimum(np.arange(nw), np.arange(nw)[::-1]).astype(np.float32)
        wy = 0.5 * (1.0 - np.cos(np.pi * np.clip(y_ramp / feather, 0.0, 1.0)))
        wx = 0.5 * (1.0 - np.cos(np.pi * np.clip(x_ramp / feather, 0.0, 1.0)))
        alpha = (wy[:, None] * wx[None, :])[..., None]

        bg_arr = np.array(bg_rgb, dtype=np.float32)[None, None, :]
        feathered = np.clip(alpha * arr + (1.0 - alpha) * bg_arr, 0, 255).astype(np.uint8)
        canvas = Image.new("RGB", (tw, th), bg_rgb)
        ox = int(round((tw - nw) * centering[0]))
        oy = int(round((th - nh) * centering[1]))
        canvas.paste(Image.fromarray(feathered, mode="RGB"), (ox, oy))
        master = canvas
        mode_used = "contain_feathered"

    dst_master.parent.mkdir(parents=True, exist_ok=True)
    dst_i2v.parent.mkdir(parents=True, exist_ok=True)
    master.save(dst_master, format="PNG", compress_level=3)

    if target_i2v_size == target_master_size:
        shutil.copy2(dst_master, dst_i2v)
    else:
        master.resize(target_i2v_size, Image.Resampling.LANCZOS).save(dst_i2v, format="PNG", compress_level=4)

    return {
        "src": str(src_path),
        "src_size": [src_w, src_h],
        "master": str(dst_master),
        "master_size": list(target_master_size),
        "i2v": str(dst_i2v),
        "i2v_size": list(target_i2v_size),
        "mode": mode_used,
    }


def load_spec(spec_path: Path, arch_override: str | None) -> dict[str, Any]:
    if not spec_path.is_file():
        raise FileNotFoundError(f"Spec file not found: {spec_path}")
    with open(spec_path, "r", encoding="utf-8") as f:
        spec = json.load(f)

    arch = (arch_override or spec.get("architecture") or "B").upper()
    if arch not in ("A", "A2", "B", "C"):
        raise ValueError(f"Unsupported architecture '{arch}'. Choose from: B, C, A, A2.")
    spec["architecture"] = arch

    scenes = sorted(spec.get("scenes", []), key=lambda x: int(x.get("index", 0)))
    if len(scenes) < 2:
        raise ValueError(f"Expected at least 2 scenes in {spec_path}, found {len(scenes)}")
    spec["scenes"] = scenes

    connectors = sorted(spec.get("connectors", []), key=lambda x: int(x.get("index", 0)))
    if arch == "B" and len(connectors) != len(scenes) - 1:
        raise ValueError(
            f"Architecture B requires N-1 ({len(scenes) - 1}) connectors in {spec_path}, found {len(connectors)}"
        )
    spec["connectors"] = connectors
    return spec


def resolve_stills_inputs(
    args: argparse.Namespace,
    scenes: list[dict[str, Any]],
    include_mobile: bool,
) -> tuple[list[Path], list[Path]]:
    n_scenes = len(scenes)
    d_paths: list[Path] = []
    m_paths: list[Path] = []

    if args.desktop_stills:
        if len(args.desktop_stills) != n_scenes:
            raise ValueError(f"--desktop-stills expected {n_scenes} paths, got {len(args.desktop_stills)}")
        d_paths = [Path(p).resolve() for p in args.desktop_stills]
        if include_mobile:
            if not args.mobile_stills or len(args.mobile_stills) != n_scenes:
                raise ValueError(f"--mobile-stills expected {n_scenes} paths when mobile is enabled")
            m_paths = [Path(p).resolve() for p in args.mobile_stills]
    elif args.stills_map:
        raw = args.stills_map.strip()
        data = json.load(open(raw, "r", encoding="utf-8")) if os.path.isfile(raw) else json.loads(raw)
        if isinstance(data.get("desktop"), list):
            d_paths = [Path(p).resolve() for p in data["desktop"]]
            if include_mobile:
                m_paths = [Path(p).resolve() for p in (data.get("mobile") or [])]
        else:
            for idx, sc in enumerate(scenes):
                sid = sc.get("id", f"scene_{idx}")
                entry = data.get(sid) or data.get(str(idx)) or {}
                d_paths.append(Path(entry["desktop"]).resolve())
                if include_mobile:
                    m_paths.append(Path(entry["mobile"]).resolve())
    elif args.stills_dir:
        sdir = Path(args.stills_dir).resolve()
        exts = ("png", "jpg", "jpeg", "webp")
        for idx, sc in enumerate(scenes):
            sid = sc.get("id", f"scene_{idx}")
            d_cands = [
                sdir / f"{stem}.{ext}"
                for stem in (f"still_{idx}", f"scene_{idx}", f"scene_{idx}_desktop", f"{idx}_{sid}_desktop", f"{sid}_desktop", sid)
                for ext in exts
            ]
            d_found = next((c for c in d_cands if c.is_file()), None)
            if not d_found:
                raise FileNotFoundError(f"Could not locate desktop still for scene {idx} ({sid}) in {sdir}")
            d_paths.append(d_found)

            if include_mobile:
                m_cands = [
                    sdir / f"{stem}.{ext}"
                    for stem in (f"still_{idx}-m", f"still_{idx}_m", f"scene_{idx}_mobile", f"{idx}_{sid}_mobile", f"{sid}_mobile", f"{sid}-m")
                    for ext in exts
                ]
                m_found = next((c for c in m_cands if c.is_file()), None)
                if not m_found:
                    raise FileNotFoundError(f"Could not locate mobile still for scene {idx} ({sid}) in {sdir}")
                m_paths.append(m_found)
    else:
        raise ValueError("Provide still paths via --stills-map, --stills-dir, or --desktop-stills.")

    for idx, p in enumerate(d_paths):
        if not p.is_file():
            raise FileNotFoundError(f"Missing desktop still #{idx}: {p}")
    if include_mobile:
        if len(m_paths) != n_scenes:
            raise ValueError(f"Expected {n_scenes} mobile stills, got {len(m_paths)}")
        for idx, p in enumerate(m_paths):
            if not p.is_file():
                raise FileNotFoundError(f"Missing mobile still #{idx}: {p}")
    return d_paths, m_paths


class ResolutionNegotiator:
    """Thread-safe tracker that auto-falls back from 1080p to 720p if the API rejects 1080p."""

    def __init__(self, desktop_res: str, mobile_res: str) -> None:
        self._lock = threading.Lock()
        self._res = {"16:9": desktop_res, "9:16": mobile_res}

    def get(self, aspect: str) -> str:
        with self._lock:
            return self._res[aspect]

    def downgrade_to_720p(self, aspect: str, reason: str) -> bool:
        with self._lock:
            if self._res[aspect] != "720p":
                old = self._res[aspect]
                self._res[aspect] = "720p"
                print(f"[WARN] Downgrading {aspect} chain resolution {old} -> 720p ({reason})", flush=True)
                return True
            return False


def ensure_single_frame_prompt(raw_prompt: str, is_mobile: bool) -> str:
    p = raw_prompt.strip()
    if "starting frame" not in p.lower() and "first frame" not in p.lower():
        p = "Use this image as the exact starting frame (frame 0). " + p
    if is_mobile and "vertical" not in p.lower() and "portrait" not in p.lower():
        p += " Native 9:16 vertical portrait framing."
    return p


def ensure_dual_frame_prompt(raw_prompt: str, is_mobile: bool) -> str:
    p = raw_prompt.strip()
    if "second image" not in p.lower() and "final frame" not in p.lower():
        p = "Use the first image as the exact starting frame and the second image as the exact final frame. " + p
    if is_mobile and "vertical" not in p.lower() and "portrait" not in p.lower():
        p += " Native 9:16 vertical portrait framing."
    return p


def run_gemini_video_job(
    gemini_bin: str,
    ffprobe_bin: str,
    job_name: str,
    prompt: str,
    inputs: list[Path],
    out_path: Path,
    aspect: str,
    duration: str,
    negotiator: ResolutionNegotiator,
    model: str = "gemini-omni-1.2-flash",
    max_retries: int = 4,
    force: bool = False,
) -> dict[str, Any]:
    if not force and is_valid_clip(ffprobe_bin, out_path, aspect):
        info = probe_video(ffprobe_bin, out_path, count_frames=False)
        print(f"[SKIP] {job_name} already valid ({info['width']}x{info['height']}, {info['duration']:.2f}s)", flush=True)
        return {"job": job_name, "status": "skipped", "path": str(out_path), **info}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = out_path.with_suffix(f".part.{os.getpid()}.{threading.get_ident()}.mp4")

    attempt = 0
    last_err = ""
    while attempt < max_retries:
        attempt += 1
        res_tier = negotiator.get(aspect)
        body_obj = {
            "generation_config": {"video_config": {"task": "image_to_video"}},
            "response_format": {
                "type": "video",
                "aspect_ratio": aspect,
                "resolution": res_tier,
                "duration": duration,
            },
        }
        cmd = [gemini_bin, "video", prompt, "-m", model]
        for inp in inputs:
            cmd.extend(["-i", str(inp)])
        cmd.extend([
            "--body",
            json.dumps(body_obj, separators=(",", ":")),
            "--poll-timeout",
            "20m",
            "--out",
            str(part_path),
        ])

        t0 = time.time()
        print(f"[START] {job_name} (attempt {attempt}/{max_retries}, {aspect} @ {res_tier})...", flush=True)
        try:
            if part_path.exists():
                part_path.unlink()
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1300)
            elapsed = time.time() - t0
            combined_msg = f"{proc.stderr}\n{proc.stdout}".strip()

            if proc.returncode != 0:
                lower_msg = combined_msg.lower()
                if res_tier != "720p" and any(
                    tok in lower_msg for tok in ["1080p", "resolution", "invalid_argument", "unsupported"]
                ):
                    if negotiator.downgrade_to_720p(aspect, combined_msg[:180]):
                        attempt -= 1
                        continue
                last_err = f"rc={proc.returncode}: {combined_msg[-500:]}"
                print(f"[WARN] {job_name} failed after {elapsed:.1f}s: {last_err}", flush=True)
            else:
                info = probe_video(ffprobe_bin, part_path, count_frames=False)
                if info.get("valid"):
                    if (aspect == "16:9" and info["width"] <= info["height"]) or (
                        aspect == "9:16" and info["height"] <= info["width"]
                    ):
                        last_err = f"wrong_orientation {info['width']}x{info['height']} for {aspect}"
                        print(f"[WARN] {job_name} {last_err}", flush=True)
                    else:
                        os.replace(part_path, out_path)
                        print(
                            f"[OK] {job_name} -> {out_path.name} "
                            f"({info['width']}x{info['height']}, {info['duration']:.2f}s, {elapsed:.1f}s)",
                            flush=True,
                        )
                        return {"job": job_name, "status": "generated", "path": str(out_path), **info}
                else:
                    last_err = f"invalid_output_video: {info.get('reason')}"
                    print(f"[WARN] {job_name} {last_err}", flush=True)
        except subprocess.TimeoutExpired:
            last_err = "subprocess_timeout_1300s"
            print(f"[WARN] {job_name} timed out after 1300s", flush=True)
        except Exception as exc:
            last_err = repr(exc)
            print(f"[WARN] {job_name} exception: {last_err}", flush=True)
        finally:
            if part_path.exists():
                try:
                    part_path.unlink()
                except OSError:
                    pass

        if attempt < max_retries:
            time.sleep(min(40, 6 * (2 ** (attempt - 1))))

    raise RuntimeError(f"{job_name} failed after {max_retries} attempts. Last error: {last_err}")


def extract_exact_first_last(
    ffmpeg_bin: str,
    ffprobe_bin: str,
    video_path: Path,
    first_png: Path,
    last_png: Path,
) -> dict[str, Any]:
    """Extracts exact frame 0 and exact frame N-1 from a rendered video (THE SEAM LAW)."""
    info = probe_video(ffprobe_bin, video_path, count_frames=True)
    if not info.get("valid"):
        raise RuntimeError(f"Cannot extract boundary frames from invalid video {video_path}: {info}")

    first_png.parent.mkdir(parents=True, exist_ok=True)
    last_png.parent.mkdir(parents=True, exist_ok=True)

    r1 = subprocess.run(
        [ffmpeg_bin, "-y", "-v", "error", "-i", str(video_path), "-vf", r"select=eq(n\,0)", "-frames:v", "1", str(first_png)],
        capture_output=True,
        text=True,
    )
    if r1.returncode != 0 or not first_png.is_file():
        raise RuntimeError(f"Failed extracting frame 0 from {video_path}: {r1.stderr}")

    nb = int(info.get("frames") or 0)
    if nb > 1:
        cmd_last = [
            ffmpeg_bin, "-y", "-v", "error", "-i", str(video_path),
            "-vf", rf"select=eq(n\,{nb - 1})", "-frames:v", "1", str(last_png),
        ]
    else:
        cmd_last = [
            ffmpeg_bin, "-y", "-v", "error", "-sseof", "-0.1", "-i", str(video_path),
            "-update", "1", "-frames:v", "1", str(last_png),
        ]
    r2 = subprocess.run(cmd_last, capture_output=True, text=True)
    if r2.returncode != 0 or not last_png.is_file():
        raise RuntimeError(f"Failed extracting last frame from {video_path}: {r2.stderr}")

    return {
        "video": str(video_path),
        "first_png": str(first_png),
        "last_png": str(last_png),
        "frames": nb,
        "width": info["width"],
        "height": info["height"],
    }


def pick_field(obj: dict[str, Any], *keys: str) -> str:
    for k in keys:
        val = obj.get(k)
        if isinstance(val, str) and val.strip():
            return val.strip()
    raise KeyError(f"Missing required prompt field (tried {keys}) in keys={list(obj.keys())}")


def is_still_only_scene(sc: dict[str, Any]) -> bool:
    """Returns True when a story beat intentionally holds on its 2K still without a dive video."""
    if str(sc.get("mode", "")).strip().lower() in ("still", "static", "poster"):
        return True
    if sc.get("dive") is False or sc.get("skipDive") is True:
        return True
    return False


def resolve_duration(item: dict[str, Any], spec_default: str | None, cli_default: str) -> str:
    raw = item.get("duration") or spec_default or cli_default
    s = str(raw).strip()
    if s.isdigit():
        return f"{s}s"
    return s


def run_dual_conditioned_with_gate(
    gemini_bin: str,
    ffmpeg_bin: str,
    ffprobe_bin: str,
    frames_dir: Path,
    j_name: str,
    j_prompt: str,
    j_inputs: list[Path],
    j_out: Path,
    j_aspect: str,
    duration: str,
    negotiator: ResolutionNegotiator,
    model: str,
    retries: int,
    force: bool,
) -> dict[str, Any]:
    res = run_gemini_video_job(
        gemini_bin, ffprobe_bin, j_name, j_prompt, j_inputs, j_out,
        j_aspect, duration, negotiator, model, retries, force,
    )
    c_first = frames_dir / f"{j_name}_first.png"
    c_last = frames_dir / f"{j_name}_last.png"
    extract_exact_first_last(ffmpeg_bin, ffprobe_bin, j_out, c_first, c_last)
    psnr_start = compute_psnr(j_inputs[0], c_first)
    psnr_end = compute_psnr(j_inputs[1], c_last)
    print(f"  [RAW SEAM] {j_name}: start={psnr_start:.2f} dB, end={psnr_end:.2f} dB", flush=True)

    if min(psnr_start, psnr_end) < 17.5:
        print(f"  [REROLL] {j_name} low raw seam ({min(psnr_start, psnr_end):.2f} dB); re-rolling once...", flush=True)
        alt_out = j_out.with_suffix(".reroll.mp4")
        alt_first = frames_dir / f"{j_name}_reroll_first.png"
        alt_last = frames_dir / f"{j_name}_reroll_last.png"
        try:
            run_gemini_video_job(
                gemini_bin, ffprobe_bin, f"{j_name}_reroll", j_prompt, j_inputs,
                alt_out, j_aspect, duration, negotiator, model, 2, True,
            )
            extract_exact_first_last(ffmpeg_bin, ffprobe_bin, alt_out, alt_first, alt_last)
            alt_p_start = compute_psnr(j_inputs[0], alt_first)
            alt_p_end = compute_psnr(j_inputs[1], alt_last)
            if min(alt_p_start, alt_p_end) > min(psnr_start, psnr_end):
                os.replace(alt_out, j_out)
                os.replace(alt_first, c_first)
                os.replace(alt_last, c_last)
                psnr_start, psnr_end = alt_p_start, alt_p_end
        except Exception as exc:
            print(f"  [WARN] {j_name} reroll failed ({exc}); keeping valid original.", flush=True)
        finally:
            for tmp in (alt_out, alt_first, alt_last):
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except OSError:
                        pass

    res["raw_psnr_start_db"] = round(psnr_start, 2)
    res["raw_psnr_end_db"] = round(psnr_end, 2)
    return res


def run_pipeline(args: argparse.Namespace) -> None:
    spec_path = Path(args.spec).resolve()
    spec = load_spec(spec_path, args.arch)
    include_mobile = False if args.no_mobile else bool(spec.get("mobile", True))

    if args.estimate_only:
        print_cost_estimate(
            spec=spec,
            include_mobile=include_mobile,
            desktop_res=args.desktop_res,
            mobile_res=args.mobile_res,
            default_dive_dur=args.dive_duration,
            default_conn_dur=args.conn_duration,
        )
        return

    gemini_bin = resolve_binary(args.gemini_bin, "GEMINI_API_BIN", ["gemini-api", "gemini-api.exe"], default_gemini_candidates())
    ffmpeg_bin = resolve_binary(args.ffmpeg_bin, "FFMPEG_BIN", ["ffmpeg", "ffmpeg.exe"], [])
    ffprobe_bin = resolve_binary(args.ffprobe_bin, "FFPROBE_BIN", ["ffprobe", "ffprobe.exe"], [])

    work_dir = Path(args.work_dir).resolve()
    arch = spec["architecture"]
    scenes = spec["scenes"]
    connectors = spec["connectors"]
    n_scenes = len(scenes)

    stills_norm_dir = work_dir / "stills_norm"
    stills_i2v_dir = work_dir / "stills_i2v"
    dives_dir = work_dir / "dives_raw"
    frames_dir = work_dir / "frames_raw"
    conns_dir = work_dir / "connectors_raw"
    for d in (stills_norm_dir, stills_i2v_dir, dives_dir, frames_dir, conns_dir):
        d.mkdir(parents=True, exist_ok=True)

    bg_hex = spec.get("backgroundHex") or spec.get("background") or "#080A0F"
    bg_rgb = parse_hex_rgb(bg_hex, (8, 10, 15))
    spec_dive_dur = spec.get("diveDuration")
    spec_conn_dur = spec.get("connDuration")
    still_only_indices = [idx for idx, sc in enumerate(scenes) if is_still_only_scene(sc)]

    chain_meta = {
        "project": spec.get("project", "scroll-world-gemini"),
        "architecture": arch,
        "scene_count": n_scenes,
        "has_connectors": arch == "B",
        "include_mobile": include_mobile,
        "still_only_indices": still_only_indices,
        "background_hex": bg_hex,
    }
    with open(work_dir / "chain_meta.json", "w", encoding="utf-8") as f:
        json.dump(chain_meta, f, indent=2)

    print(f"=== SCROLL-WORLD-GEMINI CHAIN PIPELINE ===")
    print(f"Architecture: {arch} | Scenes: {n_scenes} | Mobile 9:16: {include_mobile}")
    print(f"Spec:         {spec_path}")
    print(f"Work dir:     {work_dir}", flush=True)

    # Phase 1: Normalize Stills
    if args.phase in ("all", "normalize"):
        d_stills, m_stills = resolve_stills_inputs(args, scenes, include_mobile)
        print(f"\n--- Step 1: Normalizing {n_scenes} Stills (Mobile={include_mobile}) ---", flush=True)
        for idx in range(n_scenes):
            normalize_single_still(
                src_path=d_stills[idx],
                dst_master=stills_norm_dir / f"still_{idx}.png",
                dst_i2v=stills_i2v_dir / f"still_{idx}.png",
                target_master_size=(2560, 1440),
                target_i2v_size=(1920, 1080),
                bg_rgb=bg_rgb,
                is_mobile=False,
            )
            if include_mobile:
                normalize_single_still(
                    src_path=m_stills[idx],
                    dst_master=stills_norm_dir / f"still_{idx}-m.png",
                    dst_i2v=stills_i2v_dir / f"still_{idx}-m.png",
                    target_master_size=(1080, 1920),
                    target_i2v_size=(1080, 1920),
                    bg_rgb=bg_rgb,
                    is_mobile=True,
                )
            print(f"  [OK] Scene {idx} ({scenes[idx].get('id', idx)}) normalized.", flush=True)

    negotiator = ResolutionNegotiator(args.desktop_res, args.mobile_res)
    variants = [("", False, "16:9")] + ([("-m", True, "9:16")] if include_mobile else [])

    # Architecture C: Parallel Full-Bleed Portal Walkthrough (start=still_i, end=still_{i+1})
    if arch == "C":
        if args.phase in ("all", "dives"):
            print(f"\n--- Step 2 (Arch C): Parallel Full-Bleed Portal Legs ---", flush=True)
            portal_jobs = []
            finale_jobs = []
            for idx, sc in enumerate(scenes):
                if idx in still_only_indices:
                    print(f"  [STILL BEAT] Scene {idx} ({sc.get('id', idx)}) configured as 2K static rest beat.", flush=True)
                    continue
                clip_dur = resolve_duration(sc, spec_dive_dur, args.dive_duration)
                for suffix, is_mob, aspect in variants:
                    s_curr = stills_i2v_dir / f"still_{idx}{suffix}.png"
                    out_mp4 = dives_dir / f"dive_{idx}{suffix}.mp4"
                    raw_p = pick_field(
                        sc,
                        "divePromptMobile" if is_mob else "divePromptDesktop",
                        "legPromptMobile" if is_mob else "legPromptDesktop",
                        "divePromptDesktop",
                        "divePrompt",
                    )
                    if idx < n_scenes - 1:
                        s_next = stills_i2v_dir / f"still_{idx + 1}{suffix}.png"
                        portal_jobs.append((f"dive_{idx}{suffix}", ensure_dual_frame_prompt(raw_p, is_mob), [s_curr, s_next], out_mp4, aspect, clip_dur))
                    else:
                        finale_jobs.append((f"dive_{idx}{suffix}", ensure_single_frame_prompt(raw_p, is_mob), [s_curr], out_mp4, aspect, clip_dur))

            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                futs = [
                    pool.submit(
                        run_dual_conditioned_with_gate,
                        gemini_bin, ffmpeg_bin, ffprobe_bin, frames_dir,
                        jn, jp, ji, jo, ja, jdur, negotiator, args.model, args.retries, args.force,
                    )
                    for (jn, jp, ji, jo, ja, jdur) in portal_jobs
                ]
                futs.extend([
                    pool.submit(
                        run_gemini_video_job,
                        gemini_bin, ffprobe_bin,
                        jn, jp, ji, jo, ja, jdur, negotiator, args.model, args.retries, args.force,
                    )
                    for (jn, jp, ji, jo, ja, jdur) in finale_jobs
                ])
                for fut in as_completed(futs):
                    fut.result()

    # Architecture A / A2: Sequential Forward Continuous Walkthrough
    elif arch in ("A", "A2"):
        if args.phase in ("all", "dives"):
            print(f"\n--- Step 2 (Arch {arch}): Sequential Continuous Forward Chain ---", flush=True)
            for idx, sc in enumerate(scenes):
                if idx in still_only_indices:
                    for suffix, _, _ in variants:
                        src_img = stills_i2v_dir / f"still_{0}{suffix}.png" if idx == 0 else frames_dir / f"dive_{idx - 1}{suffix}_last.png"
                        shutil.copy2(src_img, frames_dir / f"dive_{idx}{suffix}_first.png")
                        shutil.copy2(src_img, frames_dir / f"dive_{idx}{suffix}_last.png")
                    print(f"  [STILL BEAT] Scene {idx} ({sc.get('id', idx)}) holds on static frame.", flush=True)
                    continue
                clip_dur = resolve_duration(sc, spec_dive_dur, args.dive_duration)
                step_jobs = []
                for suffix, is_mob, aspect in variants:
                    if idx == 0:
                        start_img = stills_i2v_dir / f"still_0{suffix}.png"
                    else:
                        start_img = frames_dir / f"dive_{idx - 1}{suffix}_last.png"
                    out_mp4 = dives_dir / f"dive_{idx}{suffix}.mp4"
                    raw_p = pick_field(
                        sc,
                        "divePromptMobile" if is_mob else "divePromptDesktop",
                        "legPromptMobile" if is_mob else "legPromptDesktop",
                        "divePromptDesktop",
                        "divePrompt",
                    )
                    if arch == "A2" and "same high isometric angle" not in raw_p.lower():
                        raw_p += " The camera keeps the exact same high isometric angle throughout — zero rotation, zero orbit, zero tilt."
                    step_jobs.append((suffix, f"dive_{idx}{suffix}", ensure_single_frame_prompt(raw_p, is_mob), [start_img], out_mp4, aspect, clip_dur))

                with ThreadPoolExecutor(max_workers=len(step_jobs)) as pool:
                    futs = [
                        pool.submit(
                            run_gemini_video_job,
                            gemini_bin, ffprobe_bin,
                            jn, jp, ji, jo, ja, jdur, negotiator, args.model, args.retries, args.force,
                        )
                        for (_, jn, jp, ji, jo, ja, jdur) in step_jobs
                    ]
                    for fut in as_completed(futs):
                        fut.result()

                for suffix, jn, _, _, jo, _, _ in step_jobs:
                    first_png = frames_dir / f"{jn}_first.png"
                    last_png = frames_dir / f"{jn}_last.png"
                    extract_exact_first_last(ffmpeg_bin, ffprobe_bin, jo, first_png, last_png)
                    if idx > 0:
                        poster_size = (1080, 1920) if suffix == "-m" else (2560, 1440)
                        Image.open(first_png).convert("RGB").resize(poster_size, Image.Resampling.LANCZOS).save(
                            stills_norm_dir / f"still_{idx}{suffix}.png", format="PNG", compress_level=3
                        )

    # Architecture B: Archipelago Dives + Frame-Locked Connectors
    else:
        if args.phase in ("all", "dives"):
            print(f"\n--- Step 2 (Arch B): Generating Parallel Scene Dives ---", flush=True)
            dive_jobs = []
            for idx, sc in enumerate(scenes):
                if idx in still_only_indices:
                    print(f"  [STILL BEAT] Scene {idx} ({sc.get('id', idx)}) configured as 2K static rest beat (no dive MP4).", flush=True)
                    continue
                clip_dur = resolve_duration(sc, spec_dive_dur, args.dive_duration)
                for suffix, is_mob, aspect in variants:
                    s_img = stills_i2v_dir / f"still_{idx}{suffix}.png"
                    raw_p = pick_field(
                        sc,
                        "divePromptMobile" if is_mob else "divePromptDesktop",
                        "divePromptDesktop",
                        "divePrompt",
                    )
                    dive_jobs.append((
                        f"dive_{idx}{suffix}",
                        ensure_single_frame_prompt(raw_p, is_mob),
                        [s_img],
                        dives_dir / f"dive_{idx}{suffix}.mp4",
                        aspect,
                        clip_dur,
                    ))
            if dive_jobs:
                with ThreadPoolExecutor(max_workers=args.workers) as pool:
                    futs = [
                        pool.submit(
                            run_gemini_video_job,
                            gemini_bin, ffprobe_bin,
                            jn, jp, ji, jo, ja, jdur, negotiator, args.model, args.retries, args.force,
                        )
                        for (jn, jp, ji, jo, ja, jdur) in dive_jobs
                    ]
                    for fut in as_completed(futs):
                        fut.result()

        if args.phase in ("all", "frames", "connectors"):
            print(f"\n--- Step 3 (Arch B): Extracting ACTUAL Rendered Dive Boundary Frames ---", flush=True)
            for idx in range(n_scenes):
                for suffix, _, _ in variants:
                    key = f"dive_{idx}{suffix}"
                    if idx in still_only_indices:
                        s_i2v = stills_i2v_dir / f"still_{idx}{suffix}.png"
                        shutil.copy2(s_i2v, frames_dir / f"{key}_first.png")
                        shutil.copy2(s_i2v, frames_dir / f"{key}_last.png")
                    else:
                        extract_exact_first_last(
                            ffmpeg_bin,
                            ffprobe_bin,
                            dives_dir / f"{key}.mp4",
                            frames_dir / f"{key}_first.png",
                            frames_dir / f"{key}_last.png",
                        )

        if args.phase in ("all", "connectors"):
            print(f"\n--- Step 4 (Arch B): Generating Frame-Locked Aerial Connectors ---", flush=True)
            conn_jobs = []
            for idx, conn_cfg in enumerate(connectors):
                conn_dur = resolve_duration(conn_cfg, spec_conn_dur, args.conn_duration)
                for suffix, is_mob, aspect in variants:
                    start_f = frames_dir / f"dive_{idx}{suffix}_last.png"
                    end_f = frames_dir / f"dive_{idx + 1}{suffix}_first.png"
                    raw_p = pick_field(
                        conn_cfg,
                        "connectorPromptMobile" if is_mob else "connectorPromptDesktop",
                        "connectorPromptDesktop",
                        "connectorPrompt",
                    )
                    conn_jobs.append((
                        f"conn_{idx}{suffix}",
                        ensure_dual_frame_prompt(raw_p, is_mob),
                        [start_f, end_f],
                        conns_dir / f"conn_{idx}{suffix}.mp4",
                        aspect,
                        conn_dur,
                    ))
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                futs = [
                    pool.submit(
                        run_dual_conditioned_with_gate,
                        gemini_bin, ffmpeg_bin, ffprobe_bin, frames_dir,
                        jn, jp, ji, jo, ja, jdur, negotiator, args.model, args.retries, args.force,
                    )
                    for (jn, jp, ji, jo, ja, jdur) in conn_jobs
                ]
                for fut in as_completed(futs):
                    fut.result()

    print("\n=== WORLD CHAIN GENERATION COMPLETE ===", flush=True)


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Multi-Architecture Seamless Gemini I2V Video Chain Generator")
    p.add_argument("--spec", required=True, help="Path to scroll_world_spec.json")
    p.add_argument("--work-dir", default="./world_work", help="Working directory for normalized stills & raw clips")
    p.add_argument("--arch", choices=["B", "C", "A", "A2"], help="Override world architecture (B, C, A, A2)")
    p.add_argument("--no-mobile", action="store_true", help="Skip 9:16 mobile portrait chain generation")
    p.add_argument("--phase", choices=["all", "normalize", "dives", "frames", "connectors"], default="all")
    p.add_argument("--desktop-stills", nargs="+", help="Ordered desktop 16:9 still paths")
    p.add_argument("--mobile-stills", nargs="+", help="Ordered mobile 9:16 still paths")
    p.add_argument("--stills-map", help="JSON file or inline JSON mapping desktop/mobile still paths")
    p.add_argument("--stills-dir", help="Directory containing generated stills")
    p.add_argument("--workers", type=int, default=3, help="Concurrent gemini-api video jobs (default: 3)")
    p.add_argument("--retries", type=int, default=4, help="Max retries per clip")
    p.add_argument("--model", default="gemini-omni-1.2-flash", help="Gemini video model")
    p.add_argument("--desktop-res", default="1080p", help="Desktop video resolution (auto-fallbacks to 720p)")
    p.add_argument("--mobile-res", default="1080p", help="Mobile video resolution (auto-fallbacks to 720p)")
    p.add_argument("--dive-duration", default="6s", help="Dive / leg clip duration")
    p.add_argument("--conn-duration", default="5s", help="Connector clip duration (Arch B)")
    p.add_argument("--gemini-bin", help="Explicit path to gemini-api CLI")
    p.add_argument("--ffmpeg-bin", help="Explicit path to ffmpeg")
    p.add_argument("--ffprobe-bin", help="Explicit path to ffprobe")
    p.add_argument("--estimate-only", action="store_true", help="Print exact clip counts, seconds, and AI Studio cost estimate without calling gemini-api or touching disk")
    p.add_argument("--force", action="store_true", help="Re-generate clips even if valid outputs exist")
    return p


if __name__ == "__main__":
    run_pipeline(build_arg_parser().parse_args())
