# Prompt Templates & 4 World Architectures

Keep the **Style Preamble** byte-for-byte identical across every scene still of a project (`stylePreambleDesktop` for `16:9`, `stylePreambleMobile` for `9:16`). That identical preamble is what locks lens geometry, materials, global illumination, and color science so all scenes feel like one continuous world.

---

## Choosing the Right World Architecture (Step 1.2)

| Code | Name | Visual Feel | Parallelism | Connectors? | Best For |
|---|---|---|---|---|---|
| **`C`** | **Parallel Full-Bleed Portal Walkthrough** *(Gemini + Colab flagship)* | Full-screen cinematic flight advancing forward through doorways, glass, apertures, clouds, or macro lenses — zero floating islands, zero backward pull-outs | **100% Parallel** (all clips render at once!) | None (`connectors: []`) — each clip bridges `still_i -> still_{i+1}` directly | Luxury/architectural brands, Apple-style hardware journeys, *Powers-of-Ten* macro zooms, sci-fi/nature worlds |
| **`B`** | **Archipelago Diorama Fly-Through** | Cutaway miniature islands suspended over a shared solid `#HEX` cosmos/studio background; camera dives inside each island, then hops aerially to the next | **Two-stage Parallel** (all `N` dives, then all `N-1` connectors) | Yes (`N-1` aerial connectors from `dive_i_last -> dive_{i+1}_first`) | Multi-era historical narratives, museum dioramas, clay/papercraft worlds, multi-product ecosystems |
| **`A`** | **Sequential Continuous Steadicam** | Single unbroken forward glide generated sequentially with no pre-fixed end keyframes | **Sequential** (`leg_0 -> leg_1 -> ...`) | None (`connectors: []`) | Organic room-to-room exploration where destination framing need not match a pre-approved still |
| **`A2`** | **Locked Isometric Continuous Map** | Fixed high-isometric angle gliding across one unbroken connected landscape (roads, rails, pipes, campus) | **Sequential** (or **Parallel** via `C` + locked-iso clause!) | None (`connectors: []`) | Logistics, energy grids, infrastructure, industrial campuses (Emons-style) |

---

## Universal Guardrails (Include in Every Image & Video Prompt)

1. **Zero-Typography Clause (mandatory):**
   ```text
   Strictly ZERO text, NO letters, NO numbers, NO numerals on any dial, gauge, ruler, or clock face (pure unlabelled geometric tick marks only), NO engraved words, NO plaques, NO signage text, NO watermarks, NO logos, NO UI elements.
   ```
2. **Mobile Native `9:16` Safe-Zone Clause (mandatory whenever rendering mobile):**
   - For **Archipelago (`B`)** on solid `[BG_HEX]`:
     ```text
     Composed natively in 9:16 vertical portrait framing with the focal diorama centered horizontally in the upper-middle sweet spot (between 22% and 64% from the top) and generous, completely clean solid [BG_HEX] void across the top 22% and bottom 34% of the vertical frame so glass editorial cards never obscure the central mechanism.
     ```
   - For **Full-Bleed (`C`, `A`, `A2`)**:
     ```text
     Composed natively in 9:16 vertical portrait framing with the primary architectural focal portal/subject positioned in the upper-middle third (25%–58% from top) and calm, uncluttered foreground floor/surface/atmosphere across the bottom third (66%–100%) so bottom glass editorial cards sit cleanly without hiding key action.
     ```

---

## Style Preamble Library

### 1. Full-Bleed Photoreal Architectural / Luxury (*Best with Architecture `C` or `A`*)
```text
Ultra-photorealistic editorial architectural cinematography shot on an ARRI Alexa 65 with a 28mm rectilinear prime lens, natural global illumination, physically accurate reflections, rich tactile materials ([MATERIALS: travertine, brushed bronze, fluted glass, warm oak]), subtle volumetric light shafts, shallow cinematic depth of field, full-bleed edge-to-edge composition. Cohesive color palette of [PALETTE_HEXES]. No people. Strictly ZERO text, NO letters, NO numbers, NO signage, NO logos, NO UI.
```

### 2. Full-Bleed Macro Hardware / "Powers of Ten" Scale Journey (*Best with Architecture `C`*)
```text
Ultra-crisp macro industrial product cinematography shot with a probe macro cinema lens, physically accurate studio rim lighting, anodized aerospace aluminum, sapphire crystal, copper traces, and luminous optical waveguides against deep [BG_HEX] tonal contrast, razor-sharp micro- machining textures, subtle optical bokeh. Cohesive color palette of [PALETTE_HEXES]. Strictly ZERO text, NO letters, NO part numbers, NO engravings, NO logos, NO UI.
```

### 3. Precision Architectural Museum Cutaway Diorama (*Best with Architecture `B`*)
```text
Precision architectural museum cutaway 3D diorama floating as a self-contained circular museum plinth island suspended in a pure, uniform solid [BG_HEX] background void with a soft subtle contact shadow beneath the plinth and generous clean [BG_HEX] empty space surrounding all four sides. Master-modelmaker physical miniature aesthetic combining [MATERIALS: machined brushed brass, hand-rubbed dark walnut, dressed stone, bevelled optical crown glass], photographed from an elevated three-quarter isometric angle with an 85mm macro tilt-shift studio prime lens, physically accurate global illumination, crisp micro-surface textures, and subtle volumetric light beams. Cohesive color palette of [PALETTE_HEXES]. Centered composition. Strictly ZERO text, NO letters, NO numbers, NO numerals on any clock face or dial (pure unlabelled geometric tick marks only), NO plaques, NO logos, NO UI.
```

### 4. Soft Matte Clay / Papercraft Miniature (*Best with Architecture `B` or `A2`*)
```text
Isometric 3D miniature diorama [floating as a rounded island on a plain solid [BG_HEX] background with a soft contact shadow | spanning a continuous edge-to-edge miniature landscape]. Soft matte tactile clay and warm Satin studio lighting, gentle long shadows, tilt-shift miniature depth of field. Cohesive color palette of [PALETTE_HEXES]. Centered focal composition. Strictly ZERO text, NO letters, NO numbers, NO logos.
```

---

## Video Prompt Templates (`gemini-omni-1.2-flash`)

### Mode `C` — Parallel Full-Bleed Portal / Macro Flight (`-i still_i.png -i still_{i+1}.png`)
Each leg flies **continuously forward** from keyframe `i` through a natural threshold (doorway, archway, glass pane, lens aperture, cloud layer, tunnel) directly into keyframe `i+1`:

```text
Use the first image as the exact starting frame and the second image as the exact final frame. Single continuous uncut forward camera move, no cuts, never pulling backward. Begin in the exact framing of [SCENE i] moving smoothly forward at steady cinematic speed toward [PORTAL / THRESHOLD: the glass archway / the glowing optical lens / the open vault door]; glide seamlessly straight through [THRESHOLD] as the space opens smoothly into [SCENE i+1], settling calmly into the exact composition and framing of the final frame. [STYLE_TAIL + PALETTE_HEXES]. Smooth graceful slow motion, natural parallax. Strictly no text, no letters, no numbers, no captions, no UI.
```
*(Optional finale dwell clip `dive_{N-1}` on `-i still_{N-1}.png`: gentle 6s slow push-in or subtle half-orbit settling calmly on the hero subject.)*

### Mode `B` — Archipelago Dive-In Clip (`-i still_i.png`)
```text
Use this image as the exact starting frame (frame 0). Single continuous cinematic camera move, no cuts. Begin high and outside in the exact establishing framing of [SCENE i] suspended in the pure solid [BG_HEX] void. The camera glides smoothly forward and descends toward [BUILDING / MECHANISM]; as it pushes close, the [roof / upper housing / glass cupola] gracefully parts and lifts open in slow motion to reveal the detailed interior where [INTERIOR ACTION & FOCAL PROP]. In the final second, the camera settles smoothly into a calm, rock-steady close hover framing [FOCAL POINT]. [STYLE_TAIL], pure [BG_HEX] background, smooth graceful slow motion. Strictly no text, no letters, no numbers, no captions, no UI.
```

### Mode `B` — Archipelago Frame-Locked Connector (`-i dive_i_last.png -i dive_{i+1}_first.png`)
**CRITICAL:** Inputs MUST be the actual `ffmpeg`-extracted last frame of `dive_i` and first frame of `dive_{i+1}`, never raw stills!
```text
Use the first image as the exact starting frame and the second image as the exact final frame. Single continuous uncut cinematic camera move, no cuts. The camera smoothly pulls up and back out of [SCENE i INTERIOR], rising gracefully into the pure solid [BG_HEX] space [with subtle drifting optical dust motes], glides smoothly forward across the void, and descends cleanly to settle into the exact high establishing framing of [SCENE i+1] in the final frame. Seamless flowing aerial flight, smooth graceful slow motion. Strictly no text, no letters, no numbers, no captions, no watermarks.
```

### Mode `A` & `A2` — Sequential Forward Take (`-i prev_leg_last.png`, single image input)
```text
Use this image as the exact starting frame (frame 0). Single continuous cinematic camera move, no cuts. Continue the same slow, steady forward glide without sudden acceleration. [MID-LEG MOVE, or for A2 Locked-Iso: "The camera keeps the exact same high isometric angle throughout with zero rotation, zero orbit, zero tilt, gliding straight and level as the connected landscape slides smoothly past."] Advance into [SCENE i] revealing [FOCAL DETAILS]. In the final second, settle smoothly into a calm, steady forward drift toward [NEXT DIRECTION]. [STYLE_TAIL + PALETTE_HEXES]. Strictly no text, no letters, no numbers, no captions.
```

---

## Variable Per-Beat Choreography & Pacing Library

Not every scene in a story should have the same duration or camera move. Match each beat's `"duration"`, `"scroll"`, `"linger"`, and camera verb to its dramatic role:

| Story Beat Role | Recommended `duration` | `scroll` / `linger` | Camera Verb Clause (swap into the middle of the dive/leg prompt) |
|---|---|---|---|
| **Opening Hero / Climax Reveal** | `"8s"` – `"10s"` | `scroll: 1.8`, `linger: 0.50` | *"sweeping down from a wide establishing view as the [roof / cupola / outer shell] opens gracefully to unveil [interior focal mechanism]"* |
| **Intimate Craft / Macro Detail** | `"6s"` | `scroll: 1.5`, `linger: 0.42` | *"pushing in close along the optical axis toward [the craft detail / precision escapement] until micro-textures fill the frame, then settling calmly"* |
| **Product / Sculpture Showcase** | `"6s"` – `"8s"` | `scroll: 1.6`, `linger: 0.45` | *"gliding in a smooth 90-degree half-orbit around [the hero object] with rich foreground parallax before settling cleanly"* |
| **Process / Assembly / Industrial Line** | `"5s"` – `"6s"` | `scroll: 1.3`, `linger: 0.25` | *"tracking low and laterally alongside [the line / track / optical bench] as foreground elements slide smoothly past"* |
| **Scale / Horizon Payoff** | `"6s"` – `"8s"` | `scroll: 1.7`, `linger: 0.45` | *"rising in a gentle crane-up arc to reveal the full breadth of [the landscape / orbital horizon] stretching beyond"* |
| **Brisk Transit Beat** | `"4s"` – `"5s"` | `scroll: 0.95`, `linger: 0.10` | *"gliding briskly and cleanly straight through [the archway / corridor] without lingering"* |
| **Contemplative Manifesto / Quote Pause** | *(`"mode": "still"` — 0 video cost)* | `scroll: 1.1`, `linger: 0.0` | *(No dive video generated — adjacent flights lock directly onto this scene's razor-sharp `2K` `.webp` poster at `>42 dB` PSNR!)* |

