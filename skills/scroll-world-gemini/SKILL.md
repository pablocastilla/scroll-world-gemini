---
name: scroll-world-gemini
description: >
  Build a pixel-perfect, uncut scroll-scrubbed 3D camera-flight landing page for any
  brand, product, or narrative using Google Gemini (Nano Banana 3 stills +
  gemini-omni-1.2-flash 1080p I2V) and Google Colab GPU mastering (bidirectional
  optical-flow seam locking >40 dB PSNR, 5-tap AMD FidelityFX CAS sharpening, and
  2K Retina WebP posters). Supports 4 distinct world architectures — not just floating
  islands, but also full-bleed photoreal walkthroughs, parallel portal/macro flights,
  and continuous locked-isometric maps — plus native 9:16 mobile portrait chains and
  a bounded-Blob Retina scrub engine. Adapted and modernized from oso95/scroll-world.
---

# scroll-world-gemini

Produces a high-resolution landing page where **scroll drives a pre-rendered camera**: as the visitor scrolls, the camera glides continuously through a cohesive 3D or photorealistic world with **zero visible cuts**, while editorial cards peak at each story beat.

> **Upstream attribution:** Adapted from [`oso95/scroll-world`](https://github.com/oso95/scroll-world) by `cyw`, replacing the multi-vendor Higgsfield + Monid + Codex stack with an end-to-end **Gemini + Google Colab GPU** pipeline, adding **bidirectional GPU optical-flow seam locking (`>40 dB` PSNR)**, **frequency-fused 2K Retina posters**, **bounded mobile `Blob` memory management**, and **parallel full-bleed portal walkthroughs (Architecture C)**.

---

## What Changed vs. Upstream `scroll-world`

1. **Unified Gemini Stack (Zero Monid/Higgsfield accounts):**
   - **Scene Stills:** Generated via Antigravity's native `image-generator` subagent (**Nano Banana 3** integrated quota) or `gemini-api image` CLI (`2K`/`4K` reproducible batches).
   - **Camera Flights:** Generated at native **1080p** (`16:9` desktop and `9:16` vertical mobile) via `gemini-api video -m gemini-omni-1.2-flash`, supporting both single-frame (`-i start.png`) and dual-frame (`-i start.png -i end.png`) conditioning.
2. **True Pixel-Perfect Seams (`>40 dB` PSNR) via Colab GPU (`colab-cli`):**
   - Raw I2V generators land *close* to an `--end-image` (`~21–26 dB` PSNR), leaving subtle lighting/prop shimmer at seams and `~23–25 dB` drift against the 2K poster.
   - `scripts/colab_gpu_master.py` allocates an ephemeral Colab GPU (`T4` / `L4`), runs **5-tap AMD FidelityFX Contrast-Adaptive Sharpening (CAS)**, fuses 2K high-frequency poster detail onto `frame 0`, and runs **bidirectional `DISOpticalFlow` + PyTorch CUDA `grid_sample` morphing** with forward-backward occlusion gating across the ~9 boundary frames — lifting every seam above **`40–44+ dB` PSNR** (mathematically invisible handoffs) and always releasing the VM (`colab stop`) in a `finally:` block.
3. **Four World Architectures (Not Just "Mario Galaxy" Floating Islands):**
   - Choose between **Full-Bleed Continuous Walkthroughs (`A`)**, **Locked Isometric Continuous Landscapes (`A2`)**, **Floating Cutaway Diorama Archipelagos (`B`)**, and **Parallel Full-Bleed Portal / Macro-Zoom Walkthroughs (`C`)**.
4. **Mobile-Hardened Retina Scrub Engine (`references/scrub-engine.js`):**
   - Fixes iOS/Android OOM crashes on long high-res chains with a **bounded sliding-window `Blob` cache (`ci ± 2`)** that revokes distant `objectURL`s, alongside `video.seeking` coalescing, first-touch iOS priming, `100dvh` URL-bar resize guards, and non-trapping (`touch-action: pan-y`) mobile cards.

---

## Step 0 — Bootstrap & Environment Check

1. **Stills generator (Nano Banana 3):**
   - **Inside Google Antigravity (default):** Prefer the native `image-generator` subagent (`invoke_subagent` with `TypeName: "image-generator"`), which uses built-in Nano Banana 3 quota.
   - **Important `/swarm` rule in Antigravity:** Swarm workers do not have access to `invoke_subagent`. In a `/swarm`, have the `director` worker write `pipeline/scroll_world_spec.json`, then have the **Coordinator** invoke `image-generator` in parallel for all stills (`16:9` + `9:16`) and pass the saved paths on the board to the video/GPU worker!
   - **Outside Antigravity / CI / explicit `2K`–`4K` CLI control:** Use `gemini-api image "<prompt>" --aspect-ratio 16:9 --image-size 2K --out still_0.png`.
2. **`gemini-api` CLI (video chain — paid AI Studio billing):**
   - Run `gemini-api whoami` before any paid video call and tell the user clearly: **`gemini-api video` (`gemini-omni-1.2-flash`) bills against Google AI Studio / GCP (`GEMINI_API_KEY`), NOT Antigravity's integrated quota** (whereas `image-generator` stills use Antigravity's integrated Nano Banana 3 quota at `$0` AI Studio).
   - Verify `gemini-api --help` and `gemini-api video --help` on `$PATH`. Model default: `gemini-omni-1.2-flash` (`1080p` with automatic `720p` negotiation fallback built into `scripts/world_chain.py`).
3. **`colab-cli` (`colab` / `colab.exe`) for GPU Mastering:**
   - Verify `colab --help`. `scripts/colab_gpu_master.py` uses an isolated `--config` session file, uploads a single `.tar` bundle to a `T4` (fallback `L4`) GPU VM, streams progress, downloads `mastered_bundle.tar`, verifies every file's resolution/codec/`PSNR >= 40 dB`, and stops the Colab VM automatically.
   - *Fallback:* If `colab` is unavailable, pass `--local` to `scripts/colab_gpu_master.py` to run the exact same PyTorch/OpenCV/FFmpeg mastering pipeline locally (uses local CUDA if present, or CPU).
4. **Local `python3` (`Pillow`, `numpy`) + `ffmpeg` / `ffprobe`:**
   - Used for still aspect normalization, exact `select=eq(n\,0)` / `select=eq(n\,N-1)` boundary frame extraction, and local asset verification.

---

## Step 1 — Interview the User (Skip What They Already Gave You)

If the user gives you an existing webpage or script ("use this page as the script"), extract the story beats, palette, and copy directly and only ask genuinely undecided high-impact choices. Otherwise cover:

1. **Subject & Variable Narrative Beats (ask openly in prose, never a fabricated industry multiple-choice):**
   - What is the brand, product, or story? Derive **`N` ordered scenes (`N >= 2` — e.g. 3–4 for a punchy product launch, 5–7 for a brand journey, 8–12 for an epic chronicle)** straight from the story's dramatic structure.
   - **Dives & beats are variable — shape each scene to its narrative role:**
     - Vary **clip duration per beat** (`"duration": "4s"` for brisk transitions, `"6s"` standard, `"8s"`–`"10s"` for rich hero reveals or climaxes — supported per scene and per connector in `scroll_world_spec.json`).
     - Vary **camera choreography per beat** (not every dive has to "descend and open a roof" — mix *macro push-ins*, *half-orbits*, *low lateral tracks*, *crane-up scale reveals*, *portal pass-throughs*, and *cutaway roof reveals* as each chapter demands).
     - Vary **scroll distance & dwell** (`scroll: 0.9..2.2`, `linger: 0.0..0.6`) — or even set `"mode": "still"` (`clip: null`) on a contemplative manifesto/quote beat so incoming/outgoing flights lock directly onto its razor-sharp 2K poster (`>42 dB` PSNR) with zero video generation spent on a static beat!
     - Strip mini-games or cluttered widgets — let the continuous 3D camera flight and crisp editorial typography carry the awe.
2. **World & Camera Architecture — ALWAYS match to the concept (4 modes):**
   Present the options by feel (details in `references/prompts.md`):
   - **`C` — Parallel Full-Bleed Portal / Macro Walkthrough *(Recommended for photoreal, luxury, architecture, hardware/Apple-style, or Powers-of-Ten scale journeys)*:**
     Full-screen scenes with **no floating islands**. All N keyframes are generated upfront, and all N−1 forward camera flights (`start = keyframe_i`, `end = keyframe_{i+1}` gliding forward through doorways, glass, apertures, clouds, or macro lenses — never pulling back!) render **100% in parallel**, then fuse at `>40 dB` on Colab GPU. Zero sequential style drift, zero rewind feel.
   - **`B` — Archipelago Diorama Fly-Through *(Recommended for museum miniatures, clay/papercraft, or multi-era/multi-planet jumps)*:**
     Self-contained miniature islands suspended over a shared solid background (`#080A0F` obsidian cosmos or warm studio paper). Camera dives *into* each cutaway interior (`dive_i`), then pulls up and flies across to the next island (`conn_i`).
   - **`A` — Sequential First-Person Continuous Take *(Classic single-take steadicam without end-frame conditioning)*:**
     Each leg starts from the previous leg's actual rendered last frame with no `--end-image`. Strictly sequential (`leg_0 -> leg_1 -> ...`); useful when each room should evolve organically without pre-fixing destination keyframes.
   - **`A2` — Locked Isometric Continuous Landscape *(Emons / SimCity connected map)*:**
     One unbroken connected terrain (roads, rails, pipes, campus) viewed from a fixed high isometric angle that never rotates or zooms out; scroll glides the entire landscape past the lens.
3. **Palette & Visual Style Preamble:**
   - Capture 4–6 named hexes (one unified background `--sw-bg` + per-scene `--sw-accent`s) and lock a **byte-identical style preamble** reused across every scene prompt.
4. **Mobile Native `9:16` Portrait Chain:**
   - Ask whether to render **Desktop + Native `9:16` Mobile** (recommended whenever mobile UX matters: composes dedicated vertical frames with ~22% top and ~34% bottom clean safe-zones so mobile glass cards never cover the 3D subject) or **Desktop `16:9` only** (cuts video generation spend by **50%**; the scrub engine still degrades gracefully on phones).
5. **Budget & Cost Tier — ALWAYS ask and estimate before generating any video (Free vs. Paid):**
   **Never invoke `gemini-api video` until the user explicitly chooses Free vs. Paid and approves the estimated cost for their `N` scenes, architecture, durations, and mobile choice.**
   - **Present the 4 paths clearly:**
     - **Free Option A — `$0` AI Studio (2K Retina Stills Gallery + Optional 3D/WebGL):** Generates all `N` desktop (`16:9`) + optional `N` mobile (`9:16`) stills via Antigravity `image-generator` (integrated quota), sets `"mode": "still"` (`clip: null`) on every scene (zero video calls), and pairs crisp 2K cross-dissolves / CSS Ken Burns (or real-time Blender/Three.js 3D) with the scrub engine. **Cost: `$0.00` AI Studio.**
     - **Free Option B — `$0` AI Studio via Colab GPU Open-Weights Video:** Uses the same `$0` Nano Banana 3 stills, then renders transitions on a Google Colab L4/A100 GPU with open-weights FLF2V models (e.g. Wan 2.1/2.2 FLF2V or LTX-Video at `480p`–`720p`) + `colab_gpu_master.py`. **Cost: `$0.00` AI Studio** (consumes Colab compute units; slower `~30–60+ min` and softer fine-mechanical detail than Omni 1.2).
     - **Economy Paid — AI Studio `gemini-omni-1.2-flash` at `720p` (`~$0.070/s`) + Colab T4 Upscale to `1080p`:** Cuts AI Studio video cost by **~33%** vs `1080p` (or `360p` previz at `~$0.023/s`, **~78%** cheaper), and **50%** further if Desktop-only (`--no-mobile`). Colab T4 CAS sharpening + optical-flow seam lock still outputs crisp `1920×1080` masters.
     - **Flagship Paid — AI Studio `gemini-omni-1.2-flash` at native `1080p` (`~$0.104/s`) + Colab T4 Mastering *(Highest Fidelity)*:** Native `1920×1080` + `1080×1920` renders, fastest (`~4–8 min` parallel), sharpest optical/mechanical continuity.
   - **Official `gemini-omni-1.2-flash` output rates (`$12.00 / 1M` video output tokens, plus negligible `$1.50 / 1M` input tokens):**
     | Tier | Resolution | Output Rate | Approx. Cost / sec |
     |---|---|---|---|
     | Previz | `360p` | `1,931 tok/s` | `~$0.023 / s` |
     | Economy | `720p` | `5,792 tok/s` | `~$0.070 / s` |
     | Flagship (default) | `1080p` | `8,688 tok/s` | `~$0.104 / s` |
     | Ultra | `4k` | `17,376 tok/s` | `~$0.209 / s` |
   - **Compute and present the exact upfront estimate:**
     ```text
     total_video_seconds = (sum(active_dive_durations) + sum(arch_B_connector_durations)) * (2 if mobile else 1)
     base_usd = total_video_seconds * rate_per_sec   (+ 15% reroll headroom)
     ```
     Once `pipeline/scroll_world_spec.json` is drafted, run:
     ```bash
     python scripts/world_chain.py --spec pipeline/scroll_world_spec.json --estimate-only
     ```
     Share the output (clips, seconds, Free `$0` vs. Economy `720p` vs. Flagship `1080p`, Desktop-only vs. Desktop+Mobile, plus `+15%` headroom) with the user and wait for confirmation before launching video generation.

---

## Step 2 — Author `scroll_world_spec.json` & Generate Stills (Nano Banana 3)

Write a single `scroll_world_spec.json` driving the entire pipeline (schema in `references/pipeline.md`, prompt templates in `references/prompts.md`):

- **Critical prompt rule:** Enforce **ZERO text, ZERO letters, ZERO numbers, ZERO clock numerals (use unlabelled geometric tick marks only), ZERO watermarks, ZERO UI** inside every visual prompt. Typography belongs strictly in the HTML overlay layer.
- **Mobile `9:16` safe-zone rule:** When `mobile: true`, do NOT merely crop `16:9` prompts. Compose `9:16` prompts natively with the focal subject centered in the upper-middle sweet spot (`~22%..66%` vertical band), leaving clean background/atmosphere in the bottom ~34% for the mobile editorial card.
- Generate all `N` desktop (`16:9`) stills — plus `N` mobile (`9:16`) stills when mobile is enabled — concurrently via `image-generator` (Nano Banana 3) or `gemini-api image`.
- **Visually inspect every still before rendering video:** verify cohesive lighting/angle, zero hallucinated text/numerals, and clean mobile safe margins. Re-roll any outlier individually.

*(Optional Step 3: For floating diorama islands over custom CSS gradients without video, `references/knockout.py` performs border-connected alpha flood-fill knockout. For full video chains, solid-background matching `--sw-bg` is cleaner and faster.)*

---

## Step 4 & 5 — Render the Frame-Locked Video Chain (`scripts/world_chain.py`)

**The Golden Seam Law:** Every seam between two video clips must share the **ACTUAL RENDERED BOUNDARY PIXELS** extracted via `ffmpeg` (`select=eq(n\,0)` and `select=eq(n\,N-1)`), never raw unrendered stills where an intermediate clip already exists.

Run `scripts/world_chain.py` (supports `--arch B|C|A|A2`, `--workers 3..4`, `--estimate-only` preflight costing, automatic `1080p -> 720p` fallback negotiation, idempotency/resume, and automatic raw-PSNR quality gate with reroll on `<17.5 dB` outlier drift):

- **Free Option A (`"mode": "still"` on all scenes):** Skip `gemini-api video` completely; run `--phase normalize` (or export 2K `.webp` posters directly) for `$0.00` AI Studio spend.
- **Economy Paid (`720p` or `360p` previz):** Pass `--desktop-res 720p --mobile-res 720p` (or `360p`) to `scripts/world_chain.py`, then let `scripts/colab_gpu_master.py` CAS-sharpen and upscale to `1920×1080` / `720×1280`.
- **In Architecture `B` (Dives + Connectors):**
  1. Normalizes stills to exact `2560×1440` (`16:9`) and `1080×1920` (`9:16`) masters (`1920×1080` / `1080×1920` I2V inputs) without stretching.
  2. Renders active scene dives (`dive_0 .. dive_{N-1}`) in parallel using each scene's own `"duration"` (`"4s"`..`"10s"`, default `"6s"`), while skipping any scene marked `"mode": "still"` (`"dive": false`).
  3. Extracts `dive_i_first.png` (`frame 0`) and `dive_i_last.png` (`frame N-1`) from the **actual rendered dive MP4s** (or uses the normalized still directly for `"mode": "still"` rest beats).
  4. Renders `N-1` connectors (`conn_0 .. conn_{N-2}`) using each connector's `"duration"` (default `"5s"`), passing `-i dive_i_last.png -i dive_{i+1}_first.png`.
- **In Architecture `C` (Parallel Full-Bleed Portal Walkthrough):**
  1. Normalizes the `N` full-bleed keyframes.
  2. Renders `N-1` continuous forward portal flights (`dive_0 .. dive_{N-2}`, plus optional hero dwell `dive_{N-1}`) **in parallel**, conditioning clip `i` on `-i still_i.png -i still_{i+1}.png` with forward-through-threshold motion prompts (`connectors: []` in the frontend config!).
- **In Architecture `A` / `A2` (Sequential Continuous Take):**
  1. Renders `dive_0` from `still_0.png`, extracts `dive_0_last.png`, renders `dive_1` from `dive_0_last.png`, sequentially through `dive_{N-1}` (`connectors: []`).

---

## Step 6 — Colab GPU Optical-Flow Seam Locking & Mastering (`scripts/colab_gpu_master.py`)

Never ship raw I2V outputs directly. Run `scripts/colab_gpu_master.py` to master the chain on a remote **Google Colab GPU** (`T4` / `L4`):

```bash
python scripts/colab_gpu_master.py \
  --spec pipeline/scroll_world_spec.json \
  --work-dir ./world_work \
  --out-dir ./public/assets/world \
  --gpu T4
```

What the GPU worker executes automatically:
1. **CUDA Antialiased Bicubic + 5-Tap AMD FidelityFX CAS:** Restores crisp micro-texture across all frames with local `[min, max]` neighborhood clamping (zero ringing halos).
2. **Bidirectional `DISOpticalFlow` + CUDA `grid_sample` Seam Morphing:** Warps and C1-cosine blends the ~9 boundary frames at every clip handoff with forward-backward consistency gating so disocclusions never tear, locking boundary frames to **`PSNR > 40 dB`** (typically `41–45 dB`).
3. **Frequency-Separated 2K Retina WebP Posters (`2560×1440` desktop, `1080×1920` mobile):** Fuses high-frequency 2K Nano Banana 3 detail onto `dive_i` post-codec `frame 0` color/pose (`>42 dB` match) so poster-to-video takeover is imperceptible.
4. **Scrub-Optimized H.264 Encoding:**
   - Desktop: `1920×1080`, `-c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -g 8 -keyint_min 8 -sc_threshold 0 -an -movflags +faststart` + forced final keyframe.
   - Mobile (`9:16`): `720×1280`, `-crf 21 -g 4 -keyint_min 4` (tighter GOP halves mobile hardware decoder seek latency).
5. **Visual Seam Audit Contact Sheets:** Outputs `seam_audit_desktop.png`, `seam_audit_mobile.png` (`Left | Right | 8× Diff Heatmap + PSNR dB`), and `manifest.json`, then terminates the Colab session (`colab stop`).

---

## Step 7 — Assemble the Page (`references/scrub-engine.js`)

Drop `references/scrub-engine.js` into plain HTML (`references/index-template.html`), Vite, Next.js, Astro, or Vue. It is zero-dependency vanilla JS and 100% config-compatible with upstream `mountScrollWorld`:

```js
mountScrollWorld(document.getElementById('world'), {
  brand: { name: 'Atelier Lumière', href: '#top' },
  diveScroll: 1.45,
  connScroll: 0.92,
  crossfade: 0.08,       // tiny seam band (seams are already >40 dB frame-locked!)
  maxMobileBlobs: 5,     // bounded sliding window prevents iOS Safari OOM
  sections: [
    {
      id: 'act-1',
      label: 'I · Origins',
      still: '/assets/world/poster_0.webp',
      stillMobile: '/assets/world/poster_0-m.webp',
      clip: '/assets/world/dive_0.mp4',
      clipMobile: '/assets/world/dive_0-m.mp4',
      scroll: 1.65,
      linger: 0.45,      // camera settles mid-flight while editorial card peaks
      accent: '#F2B857',
      eyebrow: '1638 – 1849',
      title: 'When measuring a flash broke the clock.',
      body: 'A 720-tooth brass wheel sliced a beam across Paris rooftops.',
      tags: ['313,000 km/s', '720 teeth']
    },
    // For a static 2K rest beat ("mode": "still"), omit clip / clipMobile (or pass null):
    // { id: 'manifesto', label: 'II · Pause', still: '/assets/world/poster_1.webp', stillMobile: '/assets/world/poster_1-m.webp', clip: null, scroll: 1.1, accent: '#C9D6DF', title: '...' },
    // ...sections 1..N-1
  ],
  // Pass conn_0..conn_{N-2} for Arch B; pass [] for Arch A / A2 / C!
  connectors: ['/assets/world/conn_0.mp4' /* ... */],
  connectorsMobile: ['/assets/world/conn_0-m.mp4' /* ... */]
});
```

---

## Step 8 — Seam, Retina & Mobile QA (Mandatory)

Verify in a real or headless browser (Playwright / Chrome DevTools) across **Desktop (`1440×900`, DPR 2)** and **Mobile Portrait (`390×844`, DPR 3, `hasTouch: true`)**:

1. **Seam Audit Gate:** Confirm `manifest.json` reports `min_psnr_db >= 40.0` on every desktop and mobile seam, inspect `seam_audit_desktop.png` / `seam_audit_mobile.png`, and screenshot live scroll positions right before and after seams (zero pop, zero black flash).
2. **Blob Seekability:** Confirm `video.seekable.end(0) > 0` and `currentTime` tracks `window.scrollY` smoothly in both scroll directions.
3. **Native Mobile `9:16` Ergonomics:**
   - Confirm `-m.mp4` and `-m.webp` load on mobile and `video.videoWidth < video.videoHeight` (`720×1280` true portrait).
   - Confirm mobile editorial cards have **no nested scrollbars** (`scrollHeight == clientHeight`, `touch-action: pan-y`) so vertical thumb swipes over the bottom card always scrub the 3D world instead of getting trapped, and never obscure the central `15%..64% vh` visual focal zone.
   - Confirm all interactive buttons meet `>= 44×44px` touch targets, `scrollWidth <= innerWidth`, and URL-bar height-only resizes do not yank scroll position.
4. **Reduced Motion:** Emulate `prefers-reduced-motion: reduce` and confirm zero `.mp4` network requests fire while 2K Retina `.webp` posters cross-dissolve cleanly.

---

## Gotchas (Hard-Won)

- **Vite 6 Windows `<style>` inline-proxy bug:** On Windows, running `vite build` when cwd drive-letter casing differs (`c:\` vs `C:\`) can fail on `<style>` blocks inside `index.html` (`[vite:html-inline-proxy]`). Put critical bg/ink defaults in inline `style="..."` attributes on `<html>`/`<body>` or an external `.css` file.
- **iOS Safari memory limit on long video chains:** Loading 15–22 full HD `Blob` videos simultaneously without eviction crashes mobile WebKit tabs. Keep `maxMobileBlobs: 5` (`ci ± 2` sliding window with `URL.revokeObjectURL`) enabled in `scrub-engine.js`.
- **Nested scroll trap on mobile cards:** Never put `overflow-y: auto; overscroll-behavior: contain` on bottom mobile overlay cards — it intercepts thumb swipes and freezes world scrubbing. Use concise copy or CSS `-webkit-line-clamp` + `touch-action: pan-y`.
- **Hallucinated clock/dial gibberish:** AI image/video models love inventing garbled numbers on gauges, rulers, and clocktowers. Explicitly state *"pure unlabelled geometric tick marks only, ZERO numerals, ZERO letters"* in every prompt.
- **Leaked Colab compute units:** Always run Colab GPU sessions through `scripts/colab_gpu_master.py` (or wrap `colab stop -s <session>` in a `finally:` block) so failed runs never leave an idle T4/L4 burning units.
