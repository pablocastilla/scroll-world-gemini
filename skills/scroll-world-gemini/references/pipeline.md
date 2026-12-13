# Gemini + Colab GPU Pipeline Reference

Unlike shell-only bash scripts, `scroll-world-gemini` ships two cross-platform, resumable Python orchestrators in `scripts/` (`world_chain.py` and `colab_gpu_master.py`) driven by a single `scroll_world_spec.json`.

---

## 1. `scroll_world_spec.json` Schema

```json
{
  "project": "Atelier Lumière — Precision Optics",
  "architecture": "C",
  "mobile": true,
  "backgroundHex": "#080A0F",
  "stylePreambleDesktop": "Byte-identical 16:9 preamble reused in every scene...",
  "stylePreambleMobile": "Byte-identical 9:16 vertical preamble with bottom 34% card safe-zone...",
  "scenes": [
    {
      "index": 0,
      "id": "facade",
      "accent": "#F2B857",
      "duration": "8s",
      "scroll": 1.8,
      "linger": 0.5,
      "stillPromptDesktop": "<stylePreambleDesktop> Subject: ...",
      "stillPromptMobile": "<stylePreambleMobile> Subject: ...",
      "divePromptDesktop": "Use the first image as the exact starting frame...",
      "divePromptMobile": "Use the first image as the exact starting frame..."
    },
    {
      "index": 1,
      "id": "manifesto-pause",
      "mode": "still",
      "accent": "#C9D6DF",
      "scroll": 1.1,
      "stillPromptDesktop": "<stylePreambleDesktop> Subject: ...",
      "stillPromptMobile": "<stylePreambleMobile> Subject: ..."
    },
    {
      "index": 2,
      "id": "atelier",
      "accent": "#58C7D8",
      "duration": "6s",
      "scroll": 1.5,
      "linger": 0.4,
      "stillPromptDesktop": "<stylePreambleDesktop> Subject: ...",
      "stillPromptMobile": "<stylePreambleMobile> Subject: ...",
      "divePromptDesktop": "Use this image as the exact starting frame...",
      "divePromptMobile": "Use this image as the exact starting frame..."
    }
  ],
  "connectors": [
    {
      "index": 0,
      "from": "facade",
      "to": "manifesto-pause",
      "duration": "5s",
      "connectorPromptDesktop": "Required ONLY when architecture == 'B'...",
      "connectorPromptMobile": "Required ONLY when architecture == 'B'..."
    }
  ]
}
```

- **`architecture`:**
  - `"C"` *(Parallel Full-Bleed Portal / Macro Walkthrough)*: `connectors` may be omitted (`[]`). Scene `i` (`0 .. N-2`) glides forward from `still_i` into `still_{i+1}` (`-i still_i -i still_{i+1}`) in parallel; Scene `N-1` renders a single-frame finale dwell (`-i still_{N-1}`).
  - `"B"` *(Archipelago Diorama Fly-Through)*: Requires `N` scenes (`N >= 2`, any count!) and `N-1` `connectors`.
  - `"A"` / `"A2"` *(Sequential Continuous Walkthrough / Locked Isometric Map)*: `connectors` omitted (`[]`). Scene `0` starts from `still_0`; Scene `i > 0` starts from `dive_{i-1}_last.png`.
- **Variable Per-Scene & Per-Connector Controls:**
  - **`N` scenes (`2` to `15+`):** Never force a rigid scene count — let the story dictate 3 acts or 10 acts.
  - **`duration` (per scene or per connector):** Override clip length per beat (`"4s"`, `"5s"`, `"6s"`, `"8s"`, `"10s"`) to give hero reveals room to breathe while keeping transit hops snappy.
  - **`mode: "still"` (or `"dive": false`):** Marks a quiet contemplative beat that holds on its razor-sharp `2K` `.webp` poster without generating a `dive_i.mp4`. Neighboring connectors/legs automatically lock (`>42 dB` PSNR) directly onto that scene's `2K` poster!

---

## 2. Generating Scene Stills (Nano Banana 3)

### Option A — Antigravity `image-generator` Subagent (Recommended, Zero API Credits)
Launch `N` parallel `image-generator` subagents (one per scene, generating both `scene_i_desktop` in `16:9` and `scene_i_mobile` in `9:16` so materials and geometry stay 100% twins). Save the resulting paths into `stills_map.json`:

```json
{
  "desktop": ["/path/to/scene_0_desktop.jpg", "/path/to/scene_1_desktop.jpg"],
  "mobile":  ["/path/to/scene_0_mobile.jpg",  "/path/to/scene_1_mobile.jpg"]
}
```

*(Reminder: inside an Antigravity `/swarm`, only the Coordinator has `invoke_subagent` — workers write `scroll_world_spec.json`, Coordinator runs `image-generator` and passes `stills_map.json` back to the video/GPU worker.)*

### Option B — Reproducible CLI Batch (`gemini-api image`)
When running outside Antigravity or when explicit `2K`/`4K` CLI control is requested:

```bash
gemini-api image "$(jq -r '.scenes[0].stillPromptDesktop' scroll_world_spec.json)" \
  --aspect-ratio 16:9 --image-size 2K --out ./stills/still_0.png

gemini-api image "$(jq -r '.scenes[0].stillPromptMobile' scroll_world_spec.json)" \
  --aspect-ratio 9:16 --image-size 2K --out ./stills/still_0-m.png
```

---

## 3. Running the Gemini I2V Video Chain (`scripts/world_chain.py`)

```bash
# Desktop 16:9 + Native Mobile 9:16 (reads architecture from spec)
python scripts/world_chain.py \
  --spec pipeline/scroll_world_spec.json \
  --stills-map stills_map.json \
  --work-dir ./world_work \
  --workers 4

# Desktop-only build (skips 9:16 renders)
python scripts/world_chain.py \
  --spec pipeline/scroll_world_spec.json \
  --stills-dir ./stills \
  --work-dir ./world_work \
  --no-mobile
```

Key features built into `world_chain.py`:
- **Zero-spend cost estimator (`--estimate-only`):** Prints exact clip counts, total video seconds, and a Free (`$0`) vs. Paid (`360p`/`720p`/`1080p`/`4k`) USD breakdown before calling `gemini-api`.
- **Idempotent resume:** Skips any already-valid `.mp4` clip so interrupted runs resume cleanly without re-spending quota.
- **Automatic `1080p -> 720p` negotiation:** Requests native `1080p` (`1920×1080` and `1080×1920`) from `gemini-omni-1.2-flash` and automatically falls back without burning a retry if an endpoint tier restricts resolution.
- **Exact `select=eq(n\,N-1)` frame extraction + `<17.5 dB` outlier reroll:** Automatically measures raw endpoint PSNR on every dual-conditioned clip and rerolls once if an outlier generation drifted.

### Cost Estimation & Budget Tiers (`--estimate-only`)

Run this before generating any video clips (requires zero stills and zero `gemini-api` calls):

```bash
# Full Desktop + Mobile estimate at default 1080p (plus 360p/720p/4k & Free $0 comparison)
python scripts/world_chain.py --spec pipeline/scroll_world_spec.json --estimate-only

# Economy Paid (720p upscaled to 1080p on Colab T4, Desktop-only = ~67% cheaper overall)
python scripts/world_chain.py --spec pipeline/scroll_world_spec.json --desktop-res 720p --no-mobile --estimate-only
```

- **Free `$0` AI Studio paths:** Set `"mode": "still"` on all scenes (2K Nano Banana 3 gallery via Antigravity `image-generator` + `--phase normalize`, `$0` AI Studio), or render open-weights FLF2V transitions on a Colab L4/A100 GPU.
- **Paid AI Studio (`gemini-omni-1.2-flash`, `$12.00 / 1M` video output tokens):** `360p` (`1,931 tok/s` ≈ `$0.023/s`), `720p` (`5,792 tok/s` ≈ `$0.070/s`, pass `--desktop-res 720p --mobile-res 720p`), `1080p` (`8,688 tok/s` ≈ `$0.104/s`), `4k` (`17,376 tok/s` ≈ `$0.209/s`). Input text/image tokens (`$1.50 / 1M`) add negligible overhead.

---

## 4. Colab GPU Optical-Flow Seam Locking & Mastering (`scripts/colab_gpu_master.py`)

```bash
# Master on an ephemeral Google Colab T4/L4 GPU via colab-cli
python scripts/colab_gpu_master.py \
  --spec pipeline/scroll_world_spec.json \
  --work-dir ./world_work \
  --out-dir ./public/assets/world \
  --gpu T4

# Fallback: run locally (uses local CUDA GPU if available, or CPU PyTorch)
python scripts/colab_gpu_master.py \
  --work-dir ./world_work \
  --out-dir ./public/assets/world \
  --local
```

### Output Contract in `--out-dir` (`public/assets/world/`)

| File | Desktop (`16:9`) | Mobile (`9:16`, when enabled) | Encoding / Purpose |
|---|---|---|---|
| Posters | `poster_0..{N-1}.webp` (`2560×1440`, q=88) | `poster_0..{N-1}-m.webp` (`1080×1920`, q=86) | Frequency-fused 2K Retina WebP locked to `dive_i[0]` (`>42 dB`) |
| Dives / Legs | `dive_0..{N-1}.mp4` (`1920×1080`) | `dive_0..{N-1}-m.mp4` (`720×1280`) | H.264 `yuv420p`, `-crf 18 -g 8` (desktop) / `-crf 21 -g 4` (mobile), `+faststart` |
| Connectors *(Arch B)* | `conn_0..{N-2}.mp4` (`1920×1080`) | `conn_0..{N-2}-m.mp4` (`720×1280`) | Bidirectional optical-flow locked (`PSNR >= 40 dB` at both ends) |
| Seam Audits | `seam_audit_desktop.png` | `seam_audit_mobile.png` | Visual 3-column (`Left | Right | 8× Diff Heatmap`) contact sheet |
| Manifest | `manifest.json` | *(included)* | SHA-256 hashes, byte sizes, GPU telemetry, and per-seam PSNR scores |
