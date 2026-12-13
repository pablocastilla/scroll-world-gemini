<div align="center">
  <img src="assets/logo.svg" alt="scroll-world-gemini logo" width="108" height="108" />
  <h1>scroll-world-gemini</h1>
  <p>
    <strong>Turn any brand, product, or story into an uncut, pixel-perfect 3D scroll-scrubbed camera-flight landing page — powered by Google Gemini &amp; Google Colab GPU mastering.</strong>
  </p>
  <p>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT License" /></a>
    <a href="https://github.com/pablocastilla/scroll-world-gemini"><img src="https://img.shields.io/badge/Agent_Skill-Antigravity_%7C_Claude_Code_%7C_Codex_%7C_Cursor-0B0F18?logo=google" alt="Compatible Agents" /></a>
    <img src="https://img.shields.io/badge/Stills-Nano_Banana_3-F2B857" alt="Nano Banana 3" />
    <img src="https://img.shields.io/badge/Video-Gemini_Omni_1.2_Flash_(1080p)-58C7D8" alt="Gemini Omni 1.2 Flash" />
    <img src="https://img.shields.io/badge/GPU_Mastering-Colab_CUDA_(%3E40_dB_PSNR)-226E3E?logo=googlecolab" alt="Colab GPU Mastering" />
  </p>
</div>

---

An agent skill & plugin — built natively for **Google Antigravity**, **Claude Code**, **Codex**, **Gemini CLI**, **Cursor**, and any `SKILL.md`-compatible coding agent — that generates immersive, **Apple-style scroll-scrubbed "fly through the world" landing pages** across **desktop (`16:9` 1080p + 2K Retina posters)** and **native vertical mobile (`9:16` portrait)**.

As the visitor scrolls, a pre-rendered camera glides continuously from scene to scene with **zero cuts and mathematically locked seams (`>40 dB` PSNR)** — whether flying through **full-bleed photorealistic architecture**, **macro hardware interiors (*Powers of Ten*)**, **continuous isometric landscapes**, or **cutaway museum dioramas**.

> **Attribution & Origin:** This project is an adaptation and architectural modernization of [**`oso95/scroll-world`**](https://github.com/oso95/scroll-world) by [`cyw`](https://github.com/oso95) (MIT License). It preserves the core scroll-scrubbed frame-handoff philosophy and `mountScrollWorld` config ergonomics while replacing the multi-vendor paid CLI stack (Monid + Higgsfield + Codex) with an end-to-end **Google Gemini + Google Colab GPU** pipeline and optical-flow seam mastering.

---

## Why `scroll-world-gemini`? (Upstream Comparison)

| Capability | Upstream `oso95/scroll-world` | `scroll-world-gemini` (This Repo) |
|---|---|---|
| **Scene Stills** | Higgsfield `gpt_image_2` credits or Codex `image_gen` | **Nano Banana 3** (`image-generator` subagent quota in Antigravity, or `gemini-api image` `2K`/`4K` CLI) |
| **Video Chain (`16:9` & `9:16`)** | Monid USD wallet (`seedance-2.0`) + Higgsfield fallback | **`gemini-omni-1.2-flash`** (`gemini-api video`, native `1080p` single- & dual-frame conditioning) |
| **Seam Precision** | Raw I2V landing (`~21–27 dB` PSNR) masked by CSS crossfade | **Colab GPU `DISOpticalFlow` + CUDA `grid_sample` morphing (`>40–44 dB` PSNR)** + visual `8×` diff Seam Audit sheets |
| **Poster → Video Takeover** | Raw still (`~23–25 dB` drift vs. video frame 0) | **Frequency-separated 2K Retina WebP fusion (`>42 dB` match to post-codec frame 0)** + **5-tap AMD FidelityFX CAS** |
| **World Architectures** | 3 modes (sequential `A` suffers style drift; parallel `B` is islands-only) | **4 modes**, adding **Architecture `C`: 100% Parallel Full-Bleed Portal / Macro Walkthroughs** |
| **Story-Driven Pacing** | Fixed clip durations & uniform dive pattern | **Variable `N` scenes (`2..15+`), per-scene/per-connector `duration` (`4s..10s`), mixed camera verbs, & `mode: "still"` 2K pause beats** |
| **Mobile Memory & Touch UX** | Greedy `Blob` loader (never revokes `objectURL`s) | **Bounded `Blob` sliding window (`ci ± 2`)** + `URL.revokeObjectURL` + `100dvh` non-trapping `touch-action: pan-y` cards |
| **OS & Script Portability** | macOS/bash 3.2 shell snippets | Cross-platform **Python 3 orchestrators** (Windows, macOS, Linux) with idempotent resume & `finally: colab stop` |

---

## Four World Architectures (Not Just Floating Islands)

`scroll-world-gemini` adapts camera grammar to your subject instead of forcing everything into miniature floating islands:

1. **Architecture `C` — Parallel Full-Bleed Portal / Macro Walkthrough *(New Flagship)***
   - Full-screen edge-to-edge scenes (**zero floating islands**). The camera only ever moves **forward** through doorways, glass facades, lens apertures, clouds, or micro-structures (*Architectural Digest*, Apple hardware deep-dives, *Powers of Ten*).
   - All `N` keyframes generate upfront and all `N-1` forward flights (`-i still_i -i still_{i+1}`) render **100% in parallel** with zero sequential style drift, then fuse seamlessly (`>40 dB`) on Colab GPU.
2. **Architecture `B` — Archipelago Cutaway Diorama Fly-Through**
   - Cohesive 3D miniature islands (museum brass/walnut cutaways, matte clay, papercraft) suspended over a unified `#HEX` void. The camera dives inside each opening structure (`dive_i`), then pulls up and glides across to the next island via frame-locked `conn_i` clips (`dive_i[END] -> dive_{i+1}[0]`).
3. **Architecture `A` — Sequential Continuous Steadicam**
   - Single unbroken forward take where each leg starts from the previous leg's extracted final frame (`-i dive_{i-1}_last.png`) with no pre-fixed destination still.
4. **Architecture `A2` — Locked Isometric Continuous Landscape**
   - Emons / *SimCity*-style connected terrain (roads, rails, pipelines, campus) filmed from one fixed high isometric angle that never rotates or tilts as the world slides smoothly past.

---

## Pipeline Architecture

```mermaid
flowchart LR
  A["scroll_world_spec.json<br/>(Story + 16:9 & 9:16 Prompts)"] --> B["Nano Banana 3<br/>(image-generator / gemini-api image)"]
  B --> C["scripts/world_chain.py<br/>(gemini-omni-1.2-flash 1080p)"]
  C -->|"Exact ffmpeg frame 0 & N-1<br/>+ Raw PSNR Gate"| D["scripts/colab_gpu_master.py<br/>(Ephemeral Colab T4/L4 GPU)"]
  D -->|"CUDA 5-tap CAS + DISOpticalFlow<br/>Seam Morphing (>40 dB PSNR)"| E["public/assets/world/<br/>1080p + 9:16 MP4s, 2K WebPs, Audit PNGs"]
  E --> F["references/scrub-engine.js<br/>(Bounded Blob Cache + 100dvh Mobile)"]
```

---

## Install

### Google Antigravity — as a Plugin (recommended)

Clone directly into your Antigravity plugins directory (loads automatically on your next turn):

```bash
# macOS / Linux
git clone https://github.com/pablocastilla/scroll-world-gemini ~/.gemini/config/plugins/scroll-world-gemini

# Windows (PowerShell)
git clone https://github.com/pablocastilla/scroll-world-gemini "$HOME\.gemini\config\plugins\scroll-world-gemini"
```

### Vercel `skills` CLI — Codex, Cursor, Claude Code, Gemini CLI & 20+ Agents

```bash
npx skills add pablocastilla/scroll-world-gemini
```

### Claude Code — via Plugin Marketplace

```text
/plugin marketplace add pablocastilla/scroll-world-gemini
/plugin install scroll-world-gemini@scroll-world-gemini
```

### Manual Drop-In Skill

Copy `skills/scroll-world-gemini` into your agent's skills directory:

```bash
git clone https://github.com/pablocastilla/scroll-world-gemini
cp -R scroll-world-gemini/skills/scroll-world-gemini ~/.gemini/config/skills/   # Antigravity / Gemini CLI
cp -R scroll-world-gemini/skills/scroll-world-gemini ~/.claude/skills/          # Claude Code
cp -R scroll-world-gemini/skills/scroll-world-gemini ~/.codex/skills/           # Codex
```

---

## Requirements

- **[`gemini-api` CLI](https://ai.google.dev/gemini-api/docs)** authenticated on `$PATH` — powers `gemini-omni-1.2-flash` (`1080p` `16:9` & `9:16` I2V video chain) and optional CLI `2K`/`4K` still generation.
- *(Inside Antigravity)* Native **`image-generator` subagent** (Nano Banana 3) — zero extra setup, uses integrated Antigravity quota.
- **`colab-cli` (`colab`)** authenticated with Google Colab compute units — allocates an ephemeral `T4`/`L4` GPU VM for CUDA CAS sharpening, optical-flow seam locking, and `libx264 -preset slow` mastering, then auto-stops the VM.
  - *No Colab?* Pass `--local` to `scripts/colab_gpu_master.py` to run the same PyTorch + OpenCV + FFmpeg mastering pass on a local CUDA GPU or CPU.
- **Python 3.10+** with `Pillow` and `numpy` locally (`torch` and `opencv-python` come pre-installed on Google Colab VMs; only needed locally when using `--local`).
- **`ffmpeg` & `ffprobe`** on `$PATH`.

---

## What's Inside

```text
scroll-world-gemini/
├── plugin.json                              # Google Antigravity plugin manifest
├── .claude-plugin/                          # Claude Code plugin & marketplace manifests
├── assets/logo.svg                          # Theme-adaptive plugin emblem
└── skills/scroll-world-gemini/
    ├── SKILL.md                             # End-to-end procedure, /swarm rules, seam laws & QA checklist
    ├── scripts/
    │   ├── world_chain.py                   # Multi-architecture (B, C, A, A2) resumable Gemini 1080p I2V generator
    │   └── colab_gpu_master.py              # Ephemeral Colab CUDA CAS + DISOpticalFlow (>40 dB) mastering orchestrator
    └── references/
        ├── prompts.md                       # Prompt templates & mobile 9:16 safe-zones for all 4 architectures
        ├── pipeline.md                      # scroll_world_spec.json schema, CLI recipes & output contract
        ├── scrub-engine.js                  # Zero-dep Retina & bounded-Blob mobile-hardened scrub engine
        ├── index-template.html              # Minimal standalone HTML mounting mountScrollWorld()
        └── knockout.py                      # Pure-Pillow border-connected flood-fill alpha knockout
```

---

## Quick Pipeline CLI Overview

Once your agent authors `pipeline/scroll_world_spec.json` and generates the Nano Banana 3 stills:

### Cost & Budget Control (Free `$0` vs. Paid)

Before spending any AI Studio balance, the skill asks whether you want a **Free (`$0` AI Studio)** path (Antigravity `image-generator` 2K stills-only gallery or Colab open-weights FLF2V) or a **Paid AI Studio** video chain (`720p` Economy `~$0.070/s` upscaled on Colab T4, or `1080p` Flagship `~$0.104/s`), and prints an exact USD estimate:

```bash
# 0. Preview exact clip count, seconds, and Free vs. Paid USD estimate (no API calls)
python skills/scroll-world-gemini/scripts/world_chain.py \
  --spec pipeline/scroll_world_spec.json \
  --estimate-only

# 1. Render the frame-locked 1080p video chain (or add --desktop-res 720p --mobile-res 720p for Economy)
python skills/scroll-world-gemini/scripts/world_chain.py \
  --spec pipeline/scroll_world_spec.json \
  --stills-map stills_map.json \
  --work-dir ./world_work \
  --workers 4

# 2. Master on Google Colab T4 GPU (>40 dB optical-flow seam lock + 2K WebP posters + audit PNGs)
python skills/scroll-world-gemini/scripts/colab_gpu_master.py \
  --spec pipeline/scroll_world_spec.json \
  --work-dir ./world_work \
  --out-dir ./public/assets/world \
  --gpu T4
```

---

## Credits & License

- Original `scroll-world` concept, seam handoff rule, and baseline scrub engine by **[cyw (`oso95/scroll-world`)](https://github.com/oso95/scroll-world)**.
- Gemini + Nano Banana 3 adaptation, Architecture `C` parallel portal pipeline, Colab CUDA `DISOpticalFlow` + 5-tap CAS + frequency-fused 2K poster mastering, and mobile bounded-Blob scrub engine by **[Pablo Castilla](https://github.com/pablocastilla)**.
- Released under the [MIT License](LICENSE).
