/* ============================================================================
   scroll-world-gemini — Retina & Mobile-Hardened Camera-Flight Scrub Engine
   ----------------------------------------------------------------------------
   Adapted and upgraded from oso95/scroll-world (MIT).
   Framework-agnostic, zero-dependency vanilla JS. Builds its own DOM + injects
   its own @layer-namespaced CSS into a host container, dropping cleanly into
   plain HTML, Vite, Next.js (useEffect), Astro, or Vue (onMounted).

   KEY UPGRADES IN SCROLL-WORLD-GEMINI
     1. Bounded Mobile Blob Sliding-Window (`ci ± 2`, max 5 live Blobs/decoders):
        Revokes distant `URL.createObjectURL` buffers + resets `video.src` so
        long 1080p/720p chains never crash iOS Safari / Android WebKit memory.
     2. Monotonic Z-Stack Seam Crossfade (`z-index: 100 + idx`, `crossfade: 0.08`):
        Next clip fades in strictly on top of the previous opaque boundary frame,
        preventing mid-seam alpha-dip background bleed.
     3. Seamless Desktop <-> Mobile Variant Switching:
        Dynamically swaps `16:9` (`clip` / `still`) and native `9:16`
        (`clipMobile` / `stillMobile`) across orientation/viewport changes,
        resetting transient fetch flags cleanly.
     4. Zero Mobile Touch Traps:
        `100vh` + `100dvh`, touch URL-bar height-only resize guard, `video.seeking`
        coalescing, silent first-touch iOS priming, `>= 44x44px` hit areas, and
        `touch-action: pan-y` clamped mobile cards (no nested scrollbars).
     5. SPA Teardown Handle:
        Returns `{ jumpTo, layout, destroy }` for clean React/Vue unmount cleanup.
   ========================================================================== */

function mountScrollWorld(container, config) {
  if (!container || !config) return null;

  const reduceMQ = window.matchMedia('(prefers-reduced-motion: reduce)');
  const coarseMQ = window.matchMedia('(hover: none) and (pointer: coarse)');
  const smallMQ = window.matchMedia('(max-width: 860px)');
  let reduce = reduceMQ.matches;

  const isMobile = () => {
    const w = window.innerWidth || 1440;
    const h = window.innerHeight || 900;
    return smallMQ.matches || ((coarseMQ.matches || w <= 1024) && h > w);
  };

  const SECTIONS = config.sections || [];
  const CONNECTORS = config.connectors || [];
  const CONNECTORS_M = config.connectorsMobile || [];
  const DIVE_W = config.diveScroll || 1.45;
  const CONN_W = config.connScroll || 0.92;
  const CROSSFADE = config.crossfade != null ? config.crossfade : 0.08;
  const MOBILE_WINDOW_RADIUS =
    config.mobileBlobRadius != null
      ? config.mobileBlobRadius
      : config.maxMobileBlobs != null
        ? Math.max(1, Math.floor((config.maxMobileBlobs - 1) / 2))
        : 2;
  const N = SECTIONS.length;
  if (!N) return null;

  injectCSS();
  container.innerHTML = '';
  container.classList.add('sw-root');
  container.dataset.viewportMode = isMobile() ? 'mobile' : 'desktop';

  // ---- Build interleaved chain: dive_0, [conn_0], dive_1, [conn_1], ..., dive_{N-1} ----
  // When `connectors` is empty (Architectures C, A, A2), legs chain directly back-to-back.
  const SEGMENTS = [];
  SECTIONS.forEach((s, i) => {
    const dive = {
      index: SEGMENTS.length,
      kind: 'dive',
      si: i,
      clip: s.clip,
      clipM: s.clipMobile,
      still: s.still,
      stillM: s.stillMobile,
      accent: s.accent,
      w: s.scroll || DIVE_W,
      linger: s.linger || 0
    };
    SEGMENTS.push(dive);
    s._seg = dive;

    if (i < N - 1 && CONNECTORS[i]) {
      SEGMENTS.push({
        index: SEGMENTS.length,
        kind: 'conn',
        si: i,
        clip: CONNECTORS[i],
        clipM: CONNECTORS_M[i],
        still: null,
        stillM: null,
        accent: SECTIONS[i + 1].accent || s.accent,
        w: s.connScroll || CONN_W,
        linger: 0
      });
    }
  });
  const NSEG = SEGMENTS.length;

  // ---- Construct DOM ----
  const sky = el('div', 'sw-sky');
  if (config.atmosphere !== false) {
    sky.appendChild(el('div', 'sw-sky__grad'));
    sky.appendChild(el('div', 'sw-sky__glow'));
  }
  const particles = el('div', 'sw-particles');
  sky.appendChild(particles);

  const scrollbar = el('div', 'sw-scrollbar');
  const scrollbarFill = el('span');
  scrollbar.appendChild(scrollbarFill);

  const topbar = el('header', 'sw-topbar');
  if (config.brand) {
    const brand = el('a', 'sw-brand');
    brand.href = config.brand.href || '#top';
    brand.appendChild(el('span', 'sw-brand__mark'));
    const nm = el('span', 'sw-brand__name');
    nm.textContent = config.brand.name || '';
    brand.appendChild(nm);
    brand.addEventListener('click', (e) => {
      if ((config.brand.href || '#top').startsWith('#')) {
        e.preventDefault();
        jumpTo(0);
      }
    });
    topbar.appendChild(brand);
  }
  const nav = el('nav', 'sw-nav');
  if (config.nav !== false) topbar.appendChild(nav);
  if (config.cta && config.cta.label) {
    const c = el('a', 'sw-topcta');
    c.href = config.cta.href || '#';
    c.textContent = config.cta.label;
    topbar.appendChild(c);
  }

  const stage = el('div', 'sw-stage');
  const copylayer = el('div', 'sw-copylayer');
  const route = el('nav', 'sw-route');
  route.setAttribute('aria-label', 'Scene navigation');
  const hint = el('div', 'sw-hint');
  const hintText = el('span');
  hintText.textContent = config.hint || 'Scroll to explore';
  hint.appendChild(hintText);
  hint.appendChild(el('i'));
  const track = el('div', 'sw-track');

  [sky, scrollbar, topbar, stage, copylayer, route, hint, track].forEach((n) => container.appendChild(n));

  // ---- Segment Visual Nodes (monotonic z-index 100 + idx) ----
  SEGMENTS.forEach((s, idx) => {
    const scene = el('div', 'sw-scene');
    scene.style.zIndex = String(100 + idx);
    scene.style.setProperty('--sw-accent', s.accent || '');

    let img = null;
    if (s.still || s.stillM) {
      img = el('img', 'sw-scene__still');
      img.alt = '';
      img.decoding = 'async';
      img.loading = idx <= 1 ? 'eager' : 'lazy';
      const poster = isMobile() && s.stillM ? s.stillM : s.still;
      if (poster) img.src = poster;
      scene.appendChild(img);
    }

    stage.appendChild(scene);
    s.el = scene;
    s.img = img;
    s.video = null;
    s.blobUrl = null;
    s.abortCtrl = null;
    s.loadedVariant = null;
    s.hasClip = false;
    s.loading = false;
    s.ready = false;
    s.painted = false;
    s.failed = false;
    s.cur = 0;
    s.target = 0;
    s.visible = false;
  });

  // ---- Per-Section Editorial Cards, Route Dots & Top Nav ----
  const copies = [];
  const dots = [];
  const navBtns = [];

  SECTIONS.forEach((s, i) => {
    const c = el('article', 'sw-copy');
    c.style.setProperty('--sw-accent', s.accent || '');
    c.innerHTML =
      `<div class="sw-copy__meta"><span class="sw-copy__num">${pad(i + 1)} / ${pad(N)}</span>` +
      (s.year ? `<span class="sw-copy__year">${esc(s.year)}</span>` : '') +
      `</div>` +
      (s.eyebrow ? `<span class="sw-copy__eyebrow">${esc(s.eyebrow)}</span>` : '') +
      (s.title ? `<h2 class="sw-copy__title">${esc(s.title)}</h2>` : '') +
      (s.body ? `<p class="sw-copy__body">${esc(s.body)}</p>` : '') +
      (s.tags && s.tags.length ? `<ul class="sw-copy__tags">${s.tags.map((t) => `<li>${esc(t)}</li>`).join('')}</ul>` : '') +
      (s.cta ? `<div class="sw-copy__cta">${ctaBtns(s.cta)}</div>` : '');
    copylayer.appendChild(c);
    copies.push(c);

    const dot = el('button', 'sw-route__dot');
    dot.type = 'button';
    dot.setAttribute('aria-label', s.label || s.title || `Scene ${i + 1}`);
    dot.style.setProperty('--sw-accent', s.accent || '');
    dot.innerHTML = `<span class="sw-route__label">${esc(s.label || '')}</span><i></i>`;
    dot.addEventListener('click', () => jumpTo(i));
    route.appendChild(dot);
    dots.push(dot);

    if (config.nav !== false) {
      const b = el('button', 'sw-nav__item');
      b.type = 'button';
      b.textContent = s.label || `0${i + 1}`;
      b.addEventListener('click', () => jumpTo(i));
      nav.appendChild(b);
      navBtns.push(b);
    }
  });

  // ---- Math & Pacing ----
  const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  const smooth = (x) => {
    const t = clamp(x);
    return t * t * (3 - 2 * t);
  };
  const lingerEase = (x, L) => {
    const l = clamp(L, 0, 0.85);
    if (l <= 0.001) return x;
    const c = x - 0.5;
    return (1 - l) * x + l * (4 * c * c * c + 0.5);
  };

  let vh = window.innerHeight || 900;
  let laidOutW = window.innerWidth || 1440;
  let currentMode = isMobile() ? 'mobile' : 'desktop';
  let totalW = 0;
  let activeIndex = -1;
  let ticking = false;
  let rafId = 0;
  let destroyed = false;
  let userReady = false;

  function syncPostersForMode(mob) {
    SEGMENTS.forEach((s) => {
      if (!s.img) return;
      const desired = mob && s.stillM ? s.stillM : s.still;
      if (desired && s.img.getAttribute('src') !== desired) {
        s.img.src = desired;
      }
    });
  }

  function evictSegment(s) {
    if (s.abortCtrl) {
      try { s.abortCtrl.abort(); } catch (e) {}
      s.abortCtrl = null;
    }
    if (s.video) {
      try {
        s.video.pause();
        s.video.removeAttribute('src');
        s.video.load();
        s.video.remove();
      } catch (e) {}
      s.video = null;
    }
    if (s.blobUrl) {
      try { URL.revokeObjectURL(s.blobUrl); } catch (e) {}
      s.blobUrl = null;
    }
    s.el.classList.remove('has-clip');
    s.loading = false;
    s.hasClip = false;
    s.ready = false;
    s.painted = false;
    s.failed = false; // Allow clean retry on re-entry or viewport variant switch
    s.loadedVariant = null;
  }

  function loadClip(s) {
    if (reduce || destroyed || s.loading || s.failed) return;
    const mob = isMobile();
    const variant = mob && s.clipM ? 'mobile' : 'desktop';
    const url = variant === 'mobile' ? s.clipM : s.clip;
    if (!url) return;

    if (s.hasClip && s.loadedVariant === variant) return;
    if (s.hasClip && s.loadedVariant !== variant) evictSegment(s);

    s.loading = true;
    const ctrl = new AbortController();
    s.abortCtrl = ctrl;

    fetch(url, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error(String(r.status)))))
      .then((blob) => {
        if (destroyed || ctrl.signal.aborted) return;
        const blobUrl = URL.createObjectURL(blob);
        const v = document.createElement('video');
        v.className = 'sw-scene__video';
        v.muted = true;
        v.defaultMuted = true;
        v.playsInline = true;
        v.preload = 'auto';
        v.setAttribute('muted', '');
        v.setAttribute('playsinline', '');
        v.setAttribute('webkit-playsinline', '');
        v.src = blobUrl;

        const markPainted = () => {
          if (s.painted) return;
          s.painted = true;
          s.el.classList.add('has-clip');
        };

        v.addEventListener('loadedmetadata', () => {
          s.ready = true;
          const dur = v.duration || 1;
          try { v.currentTime = clamp(s.target, 0, 0.999) * dur; } catch (e) {}
          read();
        });
        v.addEventListener('loadeddata', () => {
          try { v.pause(); } catch (e) {}
          if (userReady) primeVideo(v);
          markPainted();
        });
        v.addEventListener('seeked', markPainted);

        s.el.appendChild(v);
        s.video = v;
        s.blobUrl = blobUrl;
        s.loadedVariant = variant;
        s.hasClip = true;
        s.loading = false;
        s.abortCtrl = null;
      })
      .catch((err) => {
        if (err && err.name === 'AbortError') return;
        s.loading = false;
        s.failed = true;
        s.abortCtrl = null;
      });
  }

  function manageBlobWindow(ci) {
    if (reduce) return;
    const mob = isMobile();
    const loadRadius = mob ? 1 : 2;
    const keepRadius = mob ? MOBILE_WINDOW_RADIUS : Math.max(4, NSEG);

    // Load active segment first, then immediate neighbors
    const order = [ci];
    for (let d = 1; d <= loadRadius; d++) {
      if (ci + d < NSEG) order.push(ci + d);
      if (ci - d >= 0) order.push(ci - d);
    }
    order.forEach((idx) => {
      if (idx >= 0 && idx < NSEG) loadClip(SEGMENTS[idx]);
    });

    // Evict distant blobs on mobile so hardware decoders & RAM stay well under WebKit limits
    if (mob) {
      for (let i = 0; i < NSEG; i++) {
        if (Math.abs(i - ci) > keepRadius && (SEGMENTS[i].hasClip || SEGMENTS[i].loading)) {
          evictSegment(SEGMENTS[i]);
        }
      }
    }
  }

  function layout() {
    if (destroyed) return;
    vh = window.innerHeight || 900;
    laidOutW = window.innerWidth || 1440;
    const mob = isMobile();
    const nextMode = mob ? 'mobile' : 'desktop';
    container.dataset.viewportMode = nextMode;

    if (nextMode !== currentMode) {
      currentMode = nextMode;
      syncPostersForMode(mob);
      SEGMENTS.forEach((s) => { s.failed = false; });
    }

    let off = 0;
    SEGMENTS.forEach((s) => {
      s.start = off * vh;
      off += s.w;
      s.end = off * vh;
    });
    totalW = off;
    track.style.height = totalW * vh + vh + 'px';
    read();
  }

  function jumpTo(i) {
    if (i < 0 || i >= N) return;
    const seg = SECTIONS[i]._seg;
    const targetY = i === 0 ? 0 : seg.start + (seg.end - seg.start) * 0.5;
    window.scrollTo({ top: targetY, behavior: reduce ? 'auto' : 'smooth' });
  }

  function read() {
    if (destroyed) return;
    const y = Math.max(0, window.scrollY || window.pageYOffset || 0);
    const fade = Math.max(24, CROSSFADE * vh);
    let ci = 0;
    for (let i = 0; i < NSEG; i++) {
      if (y >= SEGMENTS[i].start) ci = i;
    }

    manageBlobWindow(ci);

    // Monotonic z-stack seam crossfade:
    // Segment `i` fades in across [start - fade, start] over segment `i - 1`,
    // which holds opacity 1.0 until segment `i` reaches full opacity 1.0 at `s_i.start`!
    for (let i = 0; i < NSEG; i++) {
      const s = SEGMENTS[i];
      const span = Math.max(1, s.end - s.start);
      const local = clamp((y - s.start) / span, 0, 1);
      s.target = s.linger ? lingerEase(local, s.linger) : local;

      let op = 0;
      if (i === 0) {
        op = y <= s.end + fade ? 1 : 0;
      } else if (y < s.start - fade) {
        op = 0;
      } else if (y < s.start) {
        op = smooth((y - (s.start - fade)) / fade);
      } else if (i === NSEG - 1 || y <= s.end + fade) {
        op = 1;
      } else {
        op = 0;
      }

      s.el.style.opacity = String(op);
      s.visible = op > 0.001;

      if (s.img && (!s.hasClip || !s.painted)) {
        const sc = reduce ? 1 : 1 + local * 0.06;
        s.img.style.transform = `scale(${sc.toFixed(3)})`;
      }
    }

    for (let i = 0; i < N; i++) {
      const seg = SECTIONS[i]._seg;
      const pr = clamp((y - seg.start) / Math.max(1, seg.end - seg.start), 0, 1);
      const before = y < seg.start;
      const after = y > seg.end;
      let cop;
      if (i === 0) cop = after ? 0 : smooth(1 - pr / 0.65);
      else if (i === N - 1) cop = before ? 0 : smooth(pr / 0.38);
      else cop = before || after ? 0 : smooth(1 - Math.abs(pr - 0.5) / 0.5);

      const c = copies[i];
      c.style.opacity = String(cop);
      c.style.transform = reduce ? 'none' : `translate3d(0, ${(0.5 - pr) * 3.2}vh, 0)`;
      c.style.pointerEvents = cop > 0.55 ? 'auto' : 'none';
    }

    const cur = SEGMENTS[ci];
    const near = clamp(
      cur.kind === 'dive'
        ? cur.si
        : (y - cur.start) / Math.max(1, cur.end - cur.start) > 0.5
          ? cur.si + 1
          : cur.si,
      0,
      N - 1
    );
    if (near !== activeIndex) {
      activeIndex = near;
      dots.forEach((d, k) => d.classList.toggle('is-active', k === near));
      navBtns.forEach((n, k) => n.classList.toggle('is-active', k === near));
      container.style.setProperty('--sw-accent', SECTIONS[near].accent || '');
    }

    scrollbarFill.style.transform = `scaleX(${clamp(y / Math.max(1, totalW * vh))})`;
    hint.style.opacity = String(clamp(1 - y / (0.45 * vh)));
    if (particles && !coarseMQ.matches) {
      particles.style.transform = `translate3d(0, ${-y * 0.04}px, 0)`;
    }
    ticking = false;
  }

  function raf() {
    if (destroyed) return;
    const mob = isMobile();
    const eps = mob ? 0.018 : 0.007;
    for (let i = 0; i < NSEG; i++) {
      const s = SEGMENTS[i];
      if (!s.hasClip || !s.ready || !s.video) continue;
      if (s.video.seeking) continue; // Coalesce rapid seeks so mobile decoders never stall
      if (!s.visible && Math.abs(s.cur - s.target) < 0.002) continue;
      s.cur += (s.target - s.cur) * (reduce ? 1 : 0.2);
      const dur = s.video.duration || 1;
      const t = clamp(s.cur, 0, 0.999) * dur;
      if (Math.abs(s.video.currentTime - t) > eps) {
        try { s.video.currentTime = t; } catch (e) {}
      }
    }
    rafId = requestAnimationFrame(raf);
  }

  function primeVideo(v) {
    if (!isMobile() || !v) return;
    try {
      const p = v.play();
      if (p && p.then) p.then(() => { try { v.pause(); } catch (e) {} }).catch(() => {});
    } catch (e) {}
  }

  function onFirstGesture() {
    if (userReady) return;
    userReady = true;
    SEGMENTS.forEach((s) => primeVideo(s.video));
  }

  function onScroll() {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(read);
    }
  }

  function onResize() {
    if (coarseMQ.matches && window.innerWidth === laidOutW) return;
    layout();
  }

  function onReduceChange(e) {
    reduce = e.matches;
    if (reduce) SEGMENTS.forEach(evictSegment);
    read();
  }

  window.addEventListener('pointerdown', onFirstGesture, { once: true, passive: true });
  window.addEventListener('touchstart', onFirstGesture, { once: true, passive: true });
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onResize);
  window.addEventListener('orientationchange', layout);
  window.addEventListener('load', layout);
  if (reduceMQ.addEventListener) reduceMQ.addEventListener('change', onReduceChange);

  seedParticles(particles, reduce || coarseMQ.matches);
  layout();
  rafId = requestAnimationFrame(raf);

  function destroy() {
    destroyed = true;
    cancelAnimationFrame(rafId);
    window.removeEventListener('scroll', onScroll);
    window.removeEventListener('resize', onResize);
    window.removeEventListener('orientationchange', layout);
    window.removeEventListener('load', layout);
    if (reduceMQ.removeEventListener) reduceMQ.removeEventListener('change', onReduceChange);
    SEGMENTS.forEach(evictSegment);
    container.innerHTML = '';
  }

  return { jumpTo, layout, destroy };

  // ---- DOM Helpers ----
  function el(tag, cls) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    return n;
  }
  function pad(n) {
    return String(n).padStart(2, '0');
  }
  function esc(s) {
    return String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  }
  function ctaBtns(cta) {
    let h = '';
    if (cta.primary) h += `<a class="sw-btn sw-btn--primary" href="${esc(cta.primary.href || '#')}">${esc(cta.primary.label)}</a>`;
    if (cta.secondary) h += `<a class="sw-btn sw-btn--ghost" href="${esc(cta.secondary.href || '#')}">${esc(cta.secondary.label)}</a>`;
    return h;
  }
}

function seedParticles(host, skip) {
  if (!host || skip) return;
  const seeds = [7, 23, 41, 58, 71, 88, 12, 34, 52, 66, 83, 95, 18, 29, 47, 63];
  for (let k = 0; k < 16; k++) {
    const s = document.createElement('span');
    s.className = 'sw-pt';
    s.style.left = seeds[k % seeds.length] + 'vw';
    s.style.top = ((seeds[(k * 3) % seeds.length] * 1.3) % 100) + 'vh';
    const dur = 16 + (seeds[(k * 7) % seeds.length] % 20);
    s.style.animationDuration = dur + 's';
    s.style.animationDelay = -(seeds[(k * 2) % seeds.length] % dur) + 's';
    host.appendChild(s);
  }
}

function injectCSS() {
  if (document.getElementById('sw-css')) return;
  const css = `
  .sw-root{
    --sw-bg:#080A0F;
    --sw-ink:#F4F6FA;
    --sw-ink-soft:#9AA4B8;
    --sw-accent:#F2B857;
    --sw-card-bg:rgba(10,14,22,0.72);
    --sw-card-border:rgba(255,255,255,0.10);
    --sw-font-display:"Cormorant Garamond",Georgia,"Times New Roman",serif;
    --sw-font-body:"Plus Jakarta Sans",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
    color:var(--sw-ink);
    font-family:var(--sw-font-body);
  }
  html,body{margin:0;background:var(--sw-bg,#080A0F);overflow-x:clip;}
  .sw-sky{position:fixed;inset:0;z-index:0;overflow:hidden;pointer-events:none;background:var(--sw-bg);}
  .sw-sky__grad{position:absolute;inset:-8%;background:radial-gradient(65% 45% at 70% 20%,color-mix(in srgb,var(--sw-accent) 14%,transparent),transparent 72%);}
  .sw-sky__glow{position:absolute;inset:0;background:radial-gradient(50% 40% at 50% 50%,color-mix(in srgb,var(--sw-accent) 8%,transparent),transparent 75%);}
  .sw-particles{position:absolute;inset:-5% -2%;will-change:transform;}
  .sw-pt{position:absolute;width:4px;height:4px;border-radius:50%;background:color-mix(in srgb,var(--sw-accent) 75%,#fff);opacity:0;animation:sw-drift linear infinite;}
  @keyframes sw-drift{0%{opacity:0;transform:translate3d(0,10vh,0)}20%{opacity:.42}80%{opacity:.35}100%{opacity:0;transform:translate3d(3vw,-18vh,0)}}

  .sw-scrollbar{position:fixed;top:0;left:0;right:0;height:3px;z-index:60;background:color-mix(in srgb,var(--sw-accent) 16%,transparent);}
  .sw-scrollbar span{display:block;height:100%;width:100%;transform-origin:0 50%;transform:scaleX(0);background:var(--sw-accent);transition:background-color .35s;}

  .sw-topbar{position:fixed;top:0;left:0;right:0;z-index:50;display:flex;align-items:center;justify-content:space-between;gap:14px;padding:calc(clamp(12px,2vw,22px) + env(safe-area-inset-top)) clamp(16px,4vw,56px) 12px;}
  .sw-brand{display:inline-flex;align-items:center;gap:10px;min-height:44px;padding:0 14px;border-radius:999px;text-decoration:none;color:var(--sw-ink);background:var(--sw-card-bg);backdrop-filter:blur(14px);border:1px solid var(--sw-card-border);}
  .sw-brand__mark{width:10px;height:10px;border-radius:50%;background:var(--sw-accent);box-shadow:0 0 12px var(--sw-accent);transition:background-color .35s,box-shadow .35s;}
  .sw-brand__name{font-family:var(--sw-font-display);font-weight:700;font-size:1.08rem;letter-spacing:.01em;}

  .sw-nav{display:flex;gap:4px;padding:4px;background:var(--sw-card-bg);backdrop-filter:blur(14px);border:1px solid var(--sw-card-border);border-radius:999px;}
  .sw-nav__item{font:inherit;font-size:.8rem;font-weight:600;min-height:36px;color:var(--sw-ink-soft);border:0;background:transparent;cursor:pointer;padding:6px 14px;border-radius:999px;transition:color .25s,background .25s;}
  .sw-nav__item:hover{color:var(--sw-ink);}
  .sw-nav__item.is-active{color:#080A0F;background:var(--sw-accent);}
  .sw-topcta{display:inline-flex;align-items:center;min-height:44px;text-decoration:none;font-weight:600;font-size:.88rem;color:#080A0F;background:var(--sw-accent);padding:0 20px;border-radius:999px;white-space:nowrap;}

  .sw-stage{position:fixed;inset:0;width:100%;height:100vh;height:100dvh;z-index:10;pointer-events:none;background:var(--sw-bg);}
  .sw-scene{position:absolute;inset:0;opacity:0;overflow:hidden;will-change:opacity;background:var(--sw-bg);}
  .sw-scene__video,.sw-scene__still{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:center center;}
  .sw-scene__still{z-index:1;transition:opacity .22s ease;will-change:transform;}
  .sw-scene__video{z-index:2;}
  .sw-scene.has-clip .sw-scene__still{opacity:0;}

  .sw-copylayer{position:fixed;inset:0;height:100vh;height:100dvh;z-index:20;pointer-events:none;}
  .sw-copy{position:absolute;left:clamp(18px,4.2vw,56px);bottom:clamp(28px,5vh,52px);width:min(38vw,440px);padding:24px 26px;border-radius:20px;background:var(--sw-card-bg);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);border:1px solid var(--sw-card-border);box-shadow:0 18px 48px rgba(0,0,0,0.42);opacity:0;will-change:opacity,transform;}
  .sw-copy__meta{display:flex;align-items:center;justify-content:space-between;gap:10px;}
  .sw-copy__num{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.73rem;letter-spacing:.12em;color:var(--sw-ink-soft);}
  .sw-copy__year{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.72rem;padding:3px 9px;border-radius:999px;white-space:nowrap;flex:0 0 auto;color:var(--sw-accent);border:1px solid color-mix(in srgb,var(--sw-accent) 38%,transparent);}
  .sw-copy__eyebrow{display:block;margin-top:12px;font-size:.74rem;font-weight:700;letter-spacing:.15em;text-transform:uppercase;color:var(--sw-accent);}
  .sw-copy__title{font-family:var(--sw-font-display);font-weight:700;color:var(--sw-ink);font-size:clamp(1.65rem,2.7vw,2.35rem);line-height:1.08;margin:8px 0 0;}
  .sw-copy__body{margin:12px 0 0;font-size:clamp(.92rem,1.05vw,1.02rem);line-height:1.56;color:color-mix(in srgb,var(--sw-ink) 84%,var(--sw-ink-soft));}
  .sw-copy__tags{list-style:none;display:flex;flex-wrap:wrap;gap:7px;margin:16px 0 0;padding:0;}
  .sw-copy__tags li{font-size:.76rem;font-weight:600;color:var(--sw-ink);padding:5px 11px;border-radius:999px;background:color-mix(in srgb,var(--sw-accent) 16%,transparent);border:1px solid color-mix(in srgb,var(--sw-accent) 32%,transparent);}
  .sw-copy__cta{display:flex;flex-wrap:wrap;gap:10px;margin-top:18px;pointer-events:auto;}
  .sw-btn{display:inline-flex;align-items:center;justify-content:center;min-height:44px;text-decoration:none;font-weight:600;font-size:.9rem;padding:0 22px;border-radius:999px;transition:transform .2s;}
  .sw-btn--primary{color:#080A0F;background:var(--sw-accent);}
  .sw-btn--ghost{color:var(--sw-ink);border:1px solid var(--sw-card-border);}

  .sw-route{position:fixed;right:clamp(12px,2vw,26px);top:50%;z-index:40;transform:translateY(-50%);display:flex;flex-direction:column;gap:8px;padding:12px 6px;border-radius:999px;background:var(--sw-card-bg);backdrop-filter:blur(12px);border:1px solid var(--sw-card-border);}
  .sw-route__dot{position:relative;border:0;background:transparent;cursor:pointer;width:44px;height:44px;display:grid;place-items:center;padding:0;}
  .sw-route__dot i{width:8px;height:8px;border-radius:50%;background:color-mix(in srgb,var(--sw-ink) 32%,transparent);transition:transform .25s,background .25s,box-shadow .25s;}
  .sw-route__dot.is-active i{background:var(--sw-accent);transform:scale(1.35);box-shadow:0 0 0 5px color-mix(in srgb,var(--sw-accent) 24%,transparent);}
  .sw-route__label{position:absolute;right:50px;top:50%;transform:translateY(-50%) translateX(6px);white-space:nowrap;font-size:.76rem;font-weight:600;color:var(--sw-ink);background:var(--sw-card-bg);padding:5px 11px;border-radius:999px;border:1px solid var(--sw-card-border);opacity:0;pointer-events:none;transition:opacity .22s,transform .22s;}
  .sw-route__dot:hover .sw-route__label{opacity:1;transform:translateY(-50%) translateX(0);}

  .sw-hint{position:fixed;left:50%;bottom:calc(18px + env(safe-area-inset-bottom));z-index:30;transform:translateX(-50%);display:inline-flex;align-items:center;gap:10px;padding:7px 15px;border-radius:999px;background:var(--sw-card-bg);border:1px solid var(--sw-card-border);font-size:.72rem;letter-spacing:.14em;text-transform:uppercase;color:var(--sw-ink-soft);pointer-events:none;transition:opacity .3s;}
  .sw-hint i{width:16px;height:24px;border-radius:9px;border:1.5px solid color-mix(in srgb,var(--sw-ink) 35%,transparent);position:relative;}
  .sw-hint i::after{content:"";position:absolute;left:50%;top:5px;width:3px;height:5px;border-radius:2px;background:var(--sw-accent);transform:translateX(-50%);animation:sw-wheel 1.6s ease-in-out infinite;}
  @keyframes sw-wheel{0%{opacity:0;top:4px}40%{opacity:1}100%{opacity:0;top:13px}}
  .sw-track{position:relative;z-index:1;width:100%;pointer-events:none;}

  @media (max-width:860px){
    .sw-nav,.sw-hint{display:none;}
    .sw-copy{
      left:14px;
      right:14px;
      width:auto;
      max-width:540px;
      margin:0 auto;
      bottom:calc(12px + env(safe-area-inset-bottom));
      padding:15px 17px;
      max-height:31vh;
      max-height:31dvh;
      overflow:hidden;
      touch-action:pan-y;
    }
    .sw-copy__eyebrow{display:none;}
    .sw-copy__title{font-size:clamp(1.32rem,5.4vw,1.68rem);margin-top:6px;}
    .sw-copy__body{
      font-size:.88rem;
      line-height:1.45;
      margin-top:7px;
      display:-webkit-box;
      -webkit-box-orient:vertical;
      -webkit-line-clamp:4;
      overflow:hidden;
    }
    .sw-copy__tags{margin-top:10px;gap:5px;}
    .sw-copy__tags li{font-size:.7rem;padding:3px 9px;}
    .sw-route{right:8px;top:38%;padding:6px 2px;gap:2px;}
    .sw-route__label{display:none;}
  }

  @media (prefers-reduced-motion:reduce){
    .sw-hint i::after,.sw-pt{animation:none;display:none;}
  }
  `;
  const style = document.createElement('style');
  style.id = 'sw-css';
  style.textContent = '@layer sw {\n' + css + '\n}';
  document.head.appendChild(style);
}

if (typeof module !== 'undefined' && module.exports) module.exports = { mountScrollWorld };
if (typeof window !== 'undefined') window.mountScrollWorld = mountScrollWorld;
