<script lang="ts">
  import { onDestroy, onMount } from "svelte";
  import { decodeFrame, type ArenaFrame } from "./frameDecoder";

  export let replayId: number;
  export let onBack: (() => void) | undefined = undefined;

  interface Meta {
    replay_id: number;
    engine_version: string;
    replay_engine_version: string;
    engine_mismatch: boolean;
    seed: number;
    arena_size_m: number;
    species: Array<{ slug: string; name: string }>;
    sides: string[];
  }
  interface Stats {
    t: number;
    tick: number;
    ended: boolean;
    outcome: string | null;
    you_hp_pct: number | null;
    you_alive: boolean;
    side_counts: Record<string, number>;
    alive_total: number;
  }

  const SPECIES_COLORS: Record<string, string> = {
    rat: "#b9c0cc",
    hawk: "#e8b34b",
    gator: "#58c472",
    bear: "#a97b50",
    bull: "#e07b4f",
    hunter: "#4f9dde",
    wolf: "#9aa3b2",
    gorilla: "#7d5ba6",
    lion: "#e8b34b",
    human: "#ff5d8f",
  };

  let canvas: HTMLCanvasElement;
  let minimap: HTMLCanvasElement;
  let ws: WebSocket | null = null;
  let raf = 0;
  let meta: Meta | null = null;
  let stats: Stats | null = null;
  let status = "connecting…";
  let playing = true;
  let speed = 1;
  let events: string[] = [];
  let outcome: string | null = null;
  let maxSeenT = 0;
  let endedDuration: number | null = null;

  // buffered interpolation playback: queue of frames keyed by stable agent
  // IDs (wire v2); playbackT is the sim-time currently being displayed and
  // lags the newest frame by ~1-2 frames so motion blends smoothly.
  let frameQueue: ArenaFrame[] = [];
  let playbackT: number | null = null;
  let lastNow = 0;
  let expectSeekReset = false;
  let cachedPrevFrame: ArenaFrame | null = null;
  let prevIdMap: Map<number, number> | null = null;
  let interpX = new Float32Array(0);
  let interpY = new Float32Array(0);

  function lastFrame(): ArenaFrame | null {
    return frameQueue.length ? frameQueue[frameQueue.length - 1] : null;
  }

  // camera: centre in metres + pixels per metre
  let camX = 0;
  let camY = 0;
  let zoom = 1.4;
  let followYou = false;
  let dragging = false;
  let lastPX = 0;
  let lastPY = 0;

  $: humanSpeciesIdx = meta ? meta.species.findIndex((s) => s.slug === "human") : -1;
  $: scrubMax = endedDuration ?? Math.max(maxSeenT, 0.1);
  $: youHp = stats?.you_hp_pct ?? null;

  function send(op: Record<string, unknown>) {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(op));
  }

  function fitCamera() {
    if (!canvas || !meta) return;
    const w = canvas.clientWidth || 1100;
    const h = canvas.clientHeight || 560;
    zoom = Math.min(w, h) / meta.arena_size_m;
    camX = 0;
    camY = 0;
  }

  function onFrameBuffer(frame: ArenaFrame) {
    if (expectSeekReset) {
      frameQueue = [];
      playbackT = null;
      cachedPrevFrame = null;
      prevIdMap = null;
      expectSeekReset = false;
    }
    frameQueue.push(frame);
    if (playbackT === null) playbackT = frame.t;
    if (frame.t > maxSeenT) maxSeenT = frame.t;
    while (frameQueue.length > 24) frameQueue.shift();
  }

  function renderState(now: number): { xs: Float32Array; ys: Float32Array; frame: ArenaFrame } | null {
    if (!frameQueue.length) return null;
    if (playbackT === null) playbackT = frameQueue[0].t;
    if (playing && lastNow > 0) playbackT += ((now - lastNow) / 1000) * speed;
    lastNow = now;
    // prune frames fully behind the playback bracket (keep one prev)
    while (frameQueue.length > 2 && frameQueue[1].t < playbackT) frameQueue.shift();

    let prev: ArenaFrame | null = null;
    let curr = frameQueue[frameQueue.length - 1];
    let alpha = 1;
    if (playbackT < frameQueue[0].t) {
      curr = frameQueue[0];
      alpha = 0;
    } else {
      let idx = frameQueue.length - 1;
      while (idx > 0 && frameQueue[idx].t > playbackT) idx--;
      if (idx < frameQueue.length - 1) {
        prev = frameQueue[idx];
        curr = frameQueue[idx + 1];
        const span = curr.t - prev.t;
        alpha = span > 0 ? Math.min(1, Math.max(0, (playbackT - prev.t) / span)) : 1;
      } else {
        prev = frameQueue[idx - 1] ?? null;
        curr = frameQueue[idx];
        alpha = 1;
      }
    }

    if (prev && cachedPrevFrame !== prev) {
      prevIdMap = new Map();
      for (let i = 0; i < prev.n; i++) prevIdMap.set(prev.ids[i], i);
      cachedPrevFrame = prev;
    }
    if (!prev) prevIdMap = null;

    if (interpX.length < curr.n) {
      interpX = new Float32Array(curr.n);
      interpY = new Float32Array(curr.n);
    }
    for (let i = 0; i < curr.n; i++) {
      const pi = prev && prevIdMap ? prevIdMap.get(curr.ids[i]) : undefined;
      if (pi === undefined || !prev || alpha >= 1) {
        interpX[i] = curr.x[i];
        interpY[i] = curr.y[i];
      } else {
        interpX[i] = prev.x[pi] + (curr.x[i] - prev.x[pi]) * alpha;
        interpY[i] = prev.y[pi] + (curr.y[i] - prev.y[pi]) * alpha;
      }
    }
    return { xs: interpX, ys: interpY, frame: curr };
  }

  function youPosition(
    interp: { xs: Float32Array; ys: Float32Array; frame: ArenaFrame } | null,
  ): { x: number; y: number } | null {
    if (!interp || humanSpeciesIdx < 0) return null;
    const { xs, ys, frame } = interp;
    for (let i = 0; i < frame.n; i++) {
      if (frame.species[i] === humanSpeciesIdx) return { x: xs[i], y: ys[i] };
    }
    return null;
  }

  function draw() {
    raf = requestAnimationFrame(draw);
    if (!canvas || !meta) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const dpr = window.devicePixelRatio || 1;
    const cssW = canvas.clientWidth;
    const cssH = canvas.clientHeight;
    if (canvas.width !== Math.round(cssW * dpr)) {
      canvas.width = Math.round(cssW * dpr);
      canvas.height = Math.round(cssH * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = "#0d0f14";
    ctx.fillRect(0, 0, cssW, cssH);

    const interp = renderState(performance.now());
    if (!interp) {
      ctx.fillStyle = "#9aa3b2";
      ctx.fillText("waiting for first frame…", 16, 24);
      return;
    }
    if (followYou) {
      const you = youPosition(interp);
      if (you) {
        camX = you.x;
        camY = you.y;
      }
    }
    const { xs, ys, frame } = interp;
    const toScreenX = (wx: number) => (wx - camX) * zoom + cssW / 2;
    const toScreenY = (wy: number) => (wy - camY) * zoom + cssH / 2;

    // arena border
    ctx.strokeStyle = "#333948";
    ctx.lineWidth = 1;
    const half = meta.arena_size_m / 2;
    ctx.strokeRect(toScreenX(-half), toScreenY(-half), meta.arena_size_m * zoom, meta.arena_size_m * zoom);
    // centre mark
    ctx.fillStyle = "#333948";
    ctx.fillRect(toScreenX(0) - 3, toScreenY(0) - 3, 6, 6);

    const lodSmall = frame.n > 5000;
    let currentSpecies = -1;
    for (let i = 0; i < frame.n; i++) {
      const sx = toScreenX(xs[i]);
      const sy = toScreenY(ys[i]);
      if (sx < -8 || sx > cssW + 8 || sy < -8 || sy > cssH + 8) continue;
      const sp = frame.species[i];
      if (sp !== currentSpecies) {
        currentSpecies = sp;
        const slug = meta.species[sp]?.slug ?? "";
        ctx.fillStyle = SPECIES_COLORS[slug] ?? "#cccccc";
      }
      const size = lodSmall ? 1.6 : Math.max(1.4, Math.min(5, zoom * 0.8));
      ctx.fillRect(sx - size / 2, sy - size / 2, size, size);
    }
    // HP tint pass: wounded (<35%) get a red core
    ctx.fillStyle = "rgba(224,93,93,0.9)";
    for (let i = 0; i < frame.n; i++) {
      if (frame.hp[i] >= 35) continue;
      const sx = toScreenX(xs[i]);
      const sy = toScreenY(ys[i]);
      if (sx < -4 || sx > cssW + 4 || sy < -4 || sy > cssH + 4) continue;
      ctx.fillRect(sx - 0.75, sy - 0.75, 1.5, 1.5);
    }
    // you marker (used for follow-you debugging/visibility)
    const you = youPosition(interp);
    if (you) {
      ctx.strokeStyle = "#ff5d8f";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(toScreenX(you.x), toScreenY(you.y), 7, 0, Math.PI * 2);
      ctx.stroke();
    }
    drawMinimap(frame, xs, ys, cssW, cssH);
  }

  function drawMinimap(frame: ArenaFrame, xs: Float32Array, ys: Float32Array, cssW: number, cssH: number) {
    if (!minimap || !meta) return;
    const mctx = minimap.getContext("2d");
    if (!mctx) return;
    const mw = minimap.width;
    const mh = minimap.height;
    const scale = mw / meta.arena_size_m;
    mctx.fillStyle = "#0d0f14";
    mctx.fillRect(0, 0, mw, mh);
    let currentSpecies = -1;
    for (let i = 0; i < frame.n; i++) {
      const sp = frame.species[i];
      if (sp !== currentSpecies) {
        currentSpecies = sp;
        mctx.fillStyle = SPECIES_COLORS[meta.species[sp]?.slug ?? ""] ?? "#cccccc";
      }
      const mx = (xs[i] + meta.arena_size_m / 2) * scale;
      const my = (ys[i] + meta.arena_size_m / 2) * scale;
      mctx.fillRect(mx, my, 1.4, 1.4);
    }
    // viewport rect
    const vw = (cssW / zoom) * scale;
    const vh = (cssH / zoom) * scale;
    const cxPx = (camX + meta.arena_size_m / 2) * scale;
    const cyPx = (camY + meta.arena_size_m / 2) * scale;
    mctx.strokeStyle = "#e8b34b";
    mctx.lineWidth = 1;
    mctx.strokeRect(cxPx - vw / 2, cyPx - vh / 2, vw, vh);
  }

  function onPointerDown(e: PointerEvent) {
    dragging = true;
    lastPX = e.clientX;
    lastPY = e.clientY;
    canvas.setPointerCapture(e.pointerId);
  }
  function onPointerMove(e: PointerEvent) {
    if (!dragging) return;
    const dx = e.clientX - lastPX;
    const dy = e.clientY - lastPY;
    lastPX = e.clientX;
    lastPY = e.clientY;
    camX -= dx / zoom;
    camY -= dy / zoom;
    if (followYou) followYou = false;
  }
  function onPointerUp() {
    dragging = false;
  }
  function onWheel(e: WheelEvent) {
    e.preventDefault();
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left - rect.width / 2;
    const my = e.clientY - rect.top - rect.height / 2;
    const worldBefore = { x: camX + mx / zoom, y: camY + my / zoom };
    zoom = Math.min(120, Math.max(0.15, zoom * Math.exp(-e.deltaY * 0.0012)));
    camX = worldBefore.x - mx / zoom;
    camY = worldBefore.y - my / zoom;
  }

  function togglePlay() {
    playing = !playing;
    send({ op: playing ? "play" : "pause" });
  }
  function onSpeedChange() {
    send({ op: "speed", value: speed });
  }
  function onScrub(e: Event) {
    const t = Number((e.target as HTMLInputElement).value);
    expectSeekReset = true;
    send({ op: "seek", t });
  }

  onMount(() => {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws/arena/${replayId}`);
    ws.binaryType = "arraybuffer";
    ws.onopen = () => (status = "connected");
    ws.onclose = (ev) => (status = `closed (${ev.code})`);
    ws.onerror = () => (status = "error");
    ws.onmessage = (ev) => {
      if (typeof ev.data === "string") {
        const msg = JSON.parse(ev.data);
        if (msg.type === "meta") {
          meta = msg;
          fitCamera();
        } else if (msg.type === "stats") {
          stats = msg as Stats;
          if (msg.ended && msg.outcome) {
            outcome = msg.outcome;
            endedDuration = msg.t;
          }
        } else if (msg.type === "event") {
          const label =
            msg.event === "deaths"
              ? `${msg.count}× ${msg.species} died`
              : msg.event === "you_dead"
                ? "☠ You died"
                : msg.event === "end"
                  ? `Battle over: ${msg.outcome} at ${Number(msg.t).toFixed(1)}s`
                  : String(msg.event);
          events = [`${Number(msg.t ?? 0).toFixed(1)}s — ${label}`, ...events].slice(0, 10);
          if (msg.event === "end") {
            endedDuration = Number(msg.t);
            outcome = msg.outcome;
            playing = false;
          }
        }
      } else if (ev.data instanceof ArrayBuffer) {
        onFrameBuffer(decodeFrame(ev.data));
      }
    };
    raf = requestAnimationFrame(draw);
    window.addEventListener("keydown", onArenaKey);
  });

  function onArenaKey(e: KeyboardEvent) {
    if (e.code !== "Space") return;
    const tag = (e.target as HTMLElement | null)?.tagName ?? "";
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA" || tag === "BUTTON") return;
    e.preventDefault();
    togglePlay();
  }

  onDestroy(() => {
    cancelAnimationFrame(raf);
    window.removeEventListener("keydown", onArenaKey);
    ws?.close();
  });
</script>

{#if onBack}<button on:click={onBack}>← Back</button>{/if}

<div class="card">
  <h2>Live Arena — replay #{replayId}</h2>
  {#if meta?.engine_mismatch}
    <p class="error">
      ⚠ This replay was recorded with engine {meta.replay_engine_version}, but the server runs {meta.engine_version}.
      Re-simulation may differ from the original run.
    </p>
  {/if}
  <p class="muted">
    {status}{meta ? ` · engine ${meta.engine_version} · seed ${meta.seed}` : ""}
    {#if outcome}· <strong>{outcome}</strong>{/if}
  </p>

  <div class="controls" style="margin-bottom:0.6rem">
    <button class="primary" on:click={togglePlay}>{playing ? "⏸ Pause" : "▶ Play"}</button>
    <label>
      Speed
      <select bind:value={speed} on:change={onSpeedChange}>
        {#each [0.25, 0.5, 1, 2, 4, 8, 16] as s}<option value={s}>{s}×</option>{/each}
      </select>
    </label>
    <label style="flex-direction:row;align-items:center;gap:0.35rem">
      <input type="checkbox" bind:checked={followYou} /> follow you
    </label>
    <button on:click={fitCamera}>Fit arena</button>
    <span class="muted">
      t = {(stats?.t ?? lastFrame()?.t ?? 0).toFixed(1)}s · alive {stats?.alive_total ?? lastFrame()?.n ?? "—"}
    </span>
  </div>

  <input
    type="range"
    min="0"
    max={scrubMax}
    step="0.1"
    value={stats?.t ?? 0}
    on:change={onScrub}
    style="width:100%"
    aria-label="Seek"
  />
  <p class="muted">Scrub to seek (server re-simulates from the nearest keyframe). Drag to pan, wheel to zoom.</p>

  <div style="display:flex;gap:0.8rem;align-items:flex-start">
    <canvas
      bind:this={canvas}
      style="flex:1;height:520px;background:#0d0f14;border:1px solid var(--border);border-radius:8px;touch-action:none"
      on:pointerdown={onPointerDown}
      on:pointermove={onPointerMove}
      on:pointerup={onPointerUp}
      on:wheel={onWheel}
    />
    <div>
      <canvas bind:this={minimap} width="150" height="150" style="background:#0d0f14;border:1px solid var(--border);border-radius:8px" />
      <p class="muted" style="margin:0.3rem 0">minimap</p>
      {#if meta}
        <p class="muted" style="margin:0">
          {#each meta.species as s}<span style="color:{SPECIES_COLORS[s.slug] ?? '#ccc'}">■</span> {s.slug}<br />{/each}
        </p>
      {/if}
    </div>
  </div>

  <div class="stat-grid" style="margin-top:1rem">
    <div>
      <div class="label">Your HP</div>
      {#if youHp !== null}
        <div style="width:180px;height:14px;background:var(--panel-2);border:1px solid var(--border);border-radius:7px;overflow:hidden">
          <div style="height:100%;width:{Math.max(0, Math.min(100, youHp))}%;background:{youHp > 50 ? 'var(--good)' : youHp > 25 ? 'var(--accent)' : 'var(--bad)'}"></div>
        </div>
        <div class="muted">{youHp.toFixed(0)}%{stats?.you_alive === false ? " — dead" : ""}</div>
      {:else}
        <div class="muted">—</div>
      {/if}
    </div>
    <div>
      <div class="label">Sides standing</div>
      {#if stats}
        {#each Object.entries(stats.side_counts) as [side, count]}<div>{side}: <strong>{count}</strong></div>{/each}
      {:else}
        <div class="muted">—</div>
      {/if}
    </div>
    <div style="flex:1;min-width:260px">
      <div class="label">Event ticker</div>
      {#each events as ev}<div class="muted">{ev}</div>{/each}
      {#if events.length === 0}<div class="muted">no events yet</div>{/if}
    </div>
  </div>
</div>

<style>
  .label { color: var(--muted); font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 0.3rem; }
</style>
