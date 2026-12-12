/* CAPRE intro animation. Self-contained: no libraries, no network.
   Two wireframe sheets over the same floor.
     x axis: banking-app overdraft alerts (fewer to the left)
     y axis: principal debt paydown (more toward the viewer)
   The model's score slopes along both axes. True default risk is flat along x:
   alert counts do not appear in the structural equation for default. Both are on
   screen from the start, so true risk is seen to hold while the score falls. */
(function () {
  "use strict";
  var stage = document.getElementById("intro-stage");
  if (!stage) return;
  var cv = stage.querySelector("canvas");
  var ctx = cv.getContext("2d");
  var elModel = document.getElementById("hud-model"), elTrue = document.getElementById("hud-true");
  var barModel = document.getElementById("bar-model"), barTrue = document.getElementById("bar-true");
  var elCaption = document.getElementById("intro-caption"), elToggle = document.getElementById("intro-toggle");

  /* File 04 values from docs/data/worked_cohort.json (F4).
     Shortcut = flat_priced (overdraft_alerts_12m 6 -> 1, hard_inquiries_12m 7 -> 1).
     Care     = causal_priced (auto_paydown_usd 100 -> 175). */
  var TAU = 0.1725;
  var FILE = { scoreCare0: 0.3108, score0: 0.2730, true0: 0.2131, scoreShort: 0.1549, scoreCare: 0.1324, trueCare: 0.1003 };
  var S = { x: 0.75, y: 0.25 }, A = { x: 0.25, y: 0.25 }, B = { x: 0.75, y: 0.75 };
  var LOOP = 18, STILL = 9.3, N = 20, HZ = 2.25, UNDER = 0.36;

  function sig(v) { return 1 / (1 + Math.exp(-v)); }
  // Schematic curves pass through the exported endpoints at S, A and B.
  var payStart = sig(7 * (S.y - 0.5)), payEnd = sig(7 * (B.y - 0.5));
  function payProgress(y) { return (sig(7 * (y - 0.5)) - payStart) / (payEnd - payStart); }
  function fTrue(x, y) { return lerp(FILE.true0, FILE.trueCare, payProgress(y)); }
  function fullScore(x, y) {
    var s = (S.x - x) / (S.x - A.x);
    var alertCut = (FILE.score0 - FILE.scoreShort) * (s + (s >= 0 ? 0.16 : 0.08) * Math.sin(Math.PI * s));
    return Math.max(0.045, FILE.score0 - 0.14 * payProgress(y) - alertCut);
  }
  // The refitted model omits both recording counts, so it is flat along x.
  function refitScore(x, y) { return lerp(FILE.scoreCare0, FILE.scoreCare, payProgress(y)); }
  function clamp(v) { return v < 0 ? 0 : v > 1 ? 1 : v; }
  function seg(t, a, b) { return clamp((t - a) / (b - a)); }
  function ease(u) { return u * u * (3 - 2 * u); }
  function lerp(a, b, u) { return a + (b - a) * u; }
  function pct(v) { return Math.round(v * 100) + "%"; }

  var W = 0, H = 0, dpr = 1, skin = {}, yaw = 0, cx = 0, cy = 0, scale = 1;
  function readSkin() {
    var cs = getComputedStyle(stage);
    function v(n) { return cs.getPropertyValue(n).trim(); }
    skin = { dark: stage.getAttribute("data-skin") === "dark", ink: v("--s-ink"), muted: v("--s-muted"),
             model: v("--s-model"), tru: v("--s-true"), alert: v("--s-alert"), bg: v("--s-bg") };
  }
  function resize() {
    var r = stage.getBoundingClientRect();
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    W = r.width; H = r.height;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    var narrow = W < 720;
    scale = narrow ? Math.min(W * 0.58, H * 0.40) : Math.min(W * 0.34, H * 0.78);
    cx = narrow ? W * 0.52 : W * 0.66;
    cy = narrow ? H * 0.57 : H * 0.50;
  }

  var EL = 0.50, cosE = Math.cos(EL), sinE = Math.sin(EL);
  function proj(x, y, r) {
    var X = x - 0.5, D = 0.5 - y, Z = (r - TAU) * HZ;
    var c = Math.cos(yaw), s = Math.sin(yaw);
    var X1 = X * c + D * s, D1 = -X * s + D * c;
    var depth = D1 * cosE - Z * sinE;
    var p = 1 / (1 + 0.30 * depth);
    return [cx + X1 * p * scale, cy + (-Z * cosE - D1 * sinE) * p * scale, depth];
  }

  function rgba(hex, a) {
    var h = hex.replace("#", "");
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    var n = parseInt(h, 16);
    return "rgba(" + (n >> 16 & 255) + "," + (n >> 8 & 255) + "," + (n & 255) + "," + a + ")";
  }
  /* One glowing stroke: a wide soft pass under a thin bright pass. */
  function glowStroke(color, alpha, width) {
    ctx.save();
    if (skin.dark) ctx.globalCompositeOperation = "lighter";
    ctx.lineJoin = "round"; ctx.lineCap = "round";
    ctx.strokeStyle = rgba(color, alpha * (skin.dark ? 0.16 : 0.09));
    ctx.lineWidth = width * 4.2; ctx.stroke();
    ctx.shadowColor = rgba(color, skin.dark ? 0.9 : 0.45); ctx.shadowBlur = skin.dark ? 9 : 5;
    ctx.strokeStyle = rgba(color, alpha); ctx.lineWidth = width; ctx.stroke();
    ctx.restore();
  }

  /* Stroke one wire in two parts: bright above the cutoff, dim under it. */
  function wire(pts, vals, color, alpha, width) {
    for (var pass = 0; pass < 2; pass++) {
      var any = false; ctx.beginPath();
      for (var i = 0; i < pts.length - 1; i++) {
        var above = (vals[i] + vals[i + 1]) / 2 >= TAU;
        if ((pass === 0) !== above) continue;
        ctx.moveTo(pts[i][0], pts[i][1]); ctx.lineTo(pts[i + 1][0], pts[i + 1][1]); any = true;
      }
      if (any) glowStroke(color, alpha * (pass === 0 ? 1 : UNDER), width);
    }
  }
  /* A wire sheet. reveal sweeps from the far edge to the near edge. sweep adds a moving bright band. */
  function sheet(f, color, alpha, reveal, sweep) {
    if (alpha <= 0.002 || reveal <= 0) return;
    var i, j, r, pts, vals, lim = reveal * 1.08;
    for (j = 0; j <= N; j++) {            /* lines of constant y */
      var y = j / N; if (y > lim) break;
      var edge = clamp((lim - y) / 0.08);
      var band = 1 + 1.3 * Math.exp(-Math.pow((y - sweep) / 0.07, 2));
      pts = []; vals = [];
      for (i = 0; i <= N; i++) { r = f(i / N, y); pts.push(proj(i / N, y, r)); vals.push(r); }
      wire(pts, vals, color, Math.min(alpha * edge * (0.50 + 0.40 * y) * Math.min(band, 1.8), 1), j % 5 === 0 ? 1.2 : 0.8);
    }
    for (i = 0; i <= N; i++) {            /* lines of constant x */
      var x = i / N, yMax = Math.min(1, lim);
      pts = []; vals = [];
      for (j = 0; j <= N; j++) { var yy = j / N; if (yy > yMax) break; r = f(x, yy); pts.push(proj(x, yy, r)); vals.push(r); }
      if (pts.length > 1) wire(pts, vals, color, alpha * 0.62, i % 5 === 0 ? 1.2 : 0.8);
    }
  }

  /* Where a sheet crosses the cutoff: marching squares on the grid. */
  function contour(f, alpha, reveal) {
    if (alpha <= 0.002) return;
    var i, j, lim = reveal * 1.08;
    ctx.beginPath();
    for (j = 0; j < N; j++) {
      if ((j + 1) / N > lim) break;
      for (i = 0; i < N; i++) {
        var x0 = i / N, x1 = (i + 1) / N, y0 = j / N, y1 = (j + 1) / N;
        var v = [f(x0, y0) - TAU, f(x1, y0) - TAU, f(x1, y1) - TAU, f(x0, y1) - TAU];
        var c = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], pts = [];
        for (var k = 0; k < 4; k++) {
          var m = (k + 1) % 4;
          if ((v[k] > 0) !== (v[m] > 0)) { var u = v[k] / (v[k] - v[m]); pts.push([lerp(c[k][0], c[m][0], u), lerp(c[k][1], c[m][1], u)]); }
        }
        if (pts.length === 2) {
          var p0 = proj(pts[0][0], pts[0][1], TAU), p1 = proj(pts[1][0], pts[1][1], TAU);
          ctx.moveTo(p0[0], p0[1]); ctx.lineTo(p1[0], p1[1]);
        }
      }
    }
    glowStroke(skin.alert, alpha, 1.7);
  }

  function poly(points, close) {
    ctx.beginPath();
    for (var i = 0; i < points.length; i++) { if (i) ctx.lineTo(points[i][0], points[i][1]); else ctx.moveTo(points[i][0], points[i][1]); }
    if (close) ctx.closePath();
  }
  function inkText(text, x, y, color) {
    var m = /,\s*([\d.]+)\)$/.exec(color), a = m ? +m[1] : 1;
    if (a < 0.02) return;
    ctx.lineJoin = "round"; ctx.lineWidth = 4;
    ctx.strokeStyle = rgba(skin.bg, 0.86 * a); ctx.strokeText(text, x, y);
    ctx.fillStyle = color; ctx.fillText(text, x, y);
  }
  function label(text, p, align, color, dx, dy) {
    ctx.save();
    ctx.font = '600 10.5px "IBM Plex Mono", ui-monospace, Consolas, monospace';
    if ("letterSpacing" in ctx) ctx.letterSpacing = "1.3px";
    ctx.textAlign = align; ctx.textBaseline = "middle";
    inkText(text, p[0] + (dx || 0), p[1] + (dy || 0), color);
    ctx.restore();
  }
  /* Text set along a projected edge. With arrow = true the quantity grows toward b. */
  function edgeLabel(text, a, b, color, off, arrow, bold) {
    var ang = Math.atan2(b[1] - a[1], b[0] - a[0]), flip = ang > Math.PI / 2 || ang < -Math.PI / 2;
    if (flip) ang += Math.PI;
    ctx.save();
    ctx.translate((a[0] + b[0]) / 2, (a[1] + b[1]) / 2); ctx.rotate(ang);
    ctx.font = (bold ? "600" : "400") + ' 11px "IBM Plex Mono", ui-monospace, Consolas, monospace';
    if ("letterSpacing" in ctx) ctx.letterSpacing = bold ? "1.3px" : "0.6px";
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    inkText(!arrow ? text : flip ? "\u2190 " + text : text + " \u2192", 0, off, color);
    ctx.restore();
  }
  function trail(f, from, to, u, color, alpha, dashed) {
    if (u <= 0 || alpha <= 0.002) return;
    var n = 28, pts = [];
    for (var i = 0; i <= n; i++) { var w = (i / n) * u, x = lerp(from.x, to.x, w), y = lerp(from.y, to.y, w); pts.push(proj(x, y, f(x, y) + 0.004)); }
    ctx.save(); if (dashed) ctx.setLineDash([3, 5]);
    poly(pts); glowStroke(color, alpha, dashed ? 1.2 : 2.3); ctx.restore();
  }
  function marker(p, color, alpha, pulse, big) {
    if (alpha <= 0.002) return;
    var r = big ? 5 : 4;
    ctx.save();
    if (skin.dark) ctx.globalCompositeOperation = "lighter";
    var g = ctx.createRadialGradient(p[0], p[1], 0, p[0], p[1], r * 5);
    g.addColorStop(0, rgba(color, 0.5 * alpha)); g.addColorStop(1, rgba(color, 0));
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(p[0], p[1], r * 5, 0, 6.2832); ctx.fill();
    ctx.strokeStyle = rgba(color, (1 - pulse) * 0.8 * alpha); ctx.lineWidth = 1.2;
    ctx.beginPath(); ctx.arc(p[0], p[1], r + pulse * 15, 0, 6.2832); ctx.stroke();
    ctx.restore();
    ctx.fillStyle = rgba(skin.dark ? "#ffffff" : skin.bg, alpha);
    ctx.beginPath(); ctx.arc(p[0], p[1], r, 0, 6.2832); ctx.fill();
    ctx.strokeStyle = rgba(color, alpha); ctx.lineWidth = 2.2;
    ctx.beginPath(); ctx.arc(p[0], p[1], r, 0, 6.2832); ctx.stroke();
  }

  var CAPTIONS = [
    "File 04 is flagged. Score and true risk sit above the cutoff.",
    "Cut alerts and inquiries and the score drops under the cutoff.",
    "True default risk has not moved.",
    "Same shop. The new model leaves out alerts and inquiries.",
    "Paying down the card lowers both the score and true risk."
  ];
  var lastCap = -1;

  function draw(t) {
    yaw = 0.52 + 0.17 * Math.sin((t / LOOP) * 6.2832);
    var fade = Math.min(seg(t, 0, 0.7), 1 - seg(t, LOOP - 0.9, LOOP - 0.1));
    var build = ease(seg(t, 0.1, 2.2));
    var shortU = ease(seg(t, 2.6, 5.6));
    var emph = ease(seg(t, 6.2, 7.5));          /* beat 3: the true surface comes forward */
    var ghost = build * (0.30 + 0.65 * emph);   /* the true surface is faint until then */
    var rewind = ease(seg(t, 9.8, 10.7));
    var careU = ease(seg(t, 12.9, 15.6));
    var phase = t < 2.4 ? 0 : t < 6.1 ? 1 : t < 10.7 ? 2 : t < 12.9 ? 3 : 4;
    var refit = phase >= 3;
    var fModel = refit ? refitScore : fullScore;

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.globalAlpha = fade;

    /* the cutoff as a plate: everything is read as above it or under it */
    var a00 = proj(0, 0, TAU), a10 = proj(1, 0, TAU), a11 = proj(1, 1, TAU), a01 = proj(0, 1, TAU);
    poly([a00, a10, a11, a01], true);
    ctx.fillStyle = rgba(skin.alert, (skin.dark ? 0.10 : 0.05) * build); ctx.fill();
    ctx.strokeStyle = rgba(skin.alert, 0.7 * build); ctx.lineWidth = 1; ctx.stroke();
    ctx.save(); ctx.setLineDash([2, 6]); ctx.strokeStyle = rgba(skin.alert, 0.30 * build);
    for (var g = 1; g < 4; g++) {
      poly([proj(g / 4, 0, TAU), proj(g / 4, 1, TAU)]); ctx.stroke();
      poly([proj(0, g / 4, TAU), proj(1, g / 4, TAU)]); ctx.stroke();
    }
    ctx.restore();

    /* sheets */
    var sweep = t < 2.4 ? build * 1.1 : ((t * 0.16) % 1.5) - 0.2;
    sheet(fTrue, skin.tru, ghost, build, sweep + 0.5);
    sheet(fModel, skin.model, 0.95 * (1 - 0.25 * emph), build, sweep);
    contour(fModel, 0.95, build);
    contour(fTrue, 0.35 + 0.60 * emph, build);
    if (W >= 720) label("CUTOFF " + pct(TAU), a01, "right", rgba(skin.alert, build), -12, 0);
    edgeLabel("fewer alerts & inquiries", a11, a01, rgba(skin.muted, build), 17, true, false);
    edgeLabel("more debt paydown", a10, a11, rgba(skin.muted, build), 17, true, false);
    if (W >= 720) {   /* on narrow stages the readout is the legend */
      label("MODEL SCORE", proj(0, 0, fModel(0, 0)), "right", rgba(skin.model, build), -10, 0);
      label("TRUE RISK", proj(0, 0, fTrue(0, 0)), "right", rgba(skin.tru, build), -10, 0);
    }

    /* where the applicant file sits */
    var su = shortU * (1 - rewind);
    var mx = lerp(S.x, A.x, su), my = lerp(S.y, B.y, careU);
    var pm = proj(mx, my, fModel(mx, my)), pt = proj(mx, my, fTrue(mx, my));
    var shortA = 1 - rewind;
    trail(fTrue, S, A, shortU, skin.tru, shortA, rewind > 0.5);     /* level: same height all the way */
    trail(fModel, S, A, shortU, skin.model, shortA, rewind > 0.5);
    trail(fModel, S, B, careU, skin.model, 1, false);
    trail(fTrue, S, B, careU, skin.tru, 1, false);

    var pf = proj(mx, my, TAU);
    ctx.save(); ctx.setLineDash([1, 4]); ctx.lineCap = "round";
    ctx.strokeStyle = rgba(skin.ink, 0.55 * build); ctx.lineWidth = 1.1;
    poly([pf, pm]); ctx.stroke(); poly([pf, pt]); ctx.stroke();
    ctx.restore();
    /* the gap between what the score says and what is true */
    if (Math.abs(pm[1] - pt[1]) > 3) { poly([pm, pt]); glowStroke(skin.ink, 0.8 * build, 1.3); }
    var pulse = (t * 0.9) % 1;
    marker(pt, skin.tru, build, (pulse + 0.5) % 1, false);
    marker(pm, skin.model, build, pulse, true);
    if (emph > 0 && emph < 1) {                 /* one ring to mark the moment */
      ctx.strokeStyle = rgba(skin.tru, (1 - emph) * 0.9); ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.arc(pt[0], pt[1], 6 + emph * 40, 0, 6.2832); ctx.stroke();
    }
    var tagAt = pt[1] < pm[1] ? pt : pm;
    label("FILE 04", tagAt, "center", rgba(skin.ink, build), 0, -19);

    ctx.globalAlpha = 1;

    /* readout */
    var score = fModel(mx, my);
    var truth = fTrue(mx, my);
    elModel.textContent = pct(score);
    barModel.style.inlineSize = (score / 0.36 * 100).toFixed(1) + "%";
    elTrue.textContent = pct(truth);
    barTrue.style.inlineSize = (truth / 0.36 * 100).toFixed(1) + "%";
    if (phase !== lastCap) {
      elCaption.textContent = CAPTIONS[phase];
      document.getElementById("hud-score-label").textContent = refit ? "Refit score" : "Model score";
      lastCap = phase;
    }
  }

  /* clock */
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var playing = !reduce, visible = true, t0 = 0, tNow = reduce ? STILL : 0, raf = 0;
  function setToggle() {
    elToggle.textContent = playing ? "Pause" : "Play";
    elToggle.setAttribute("aria-label", playing ? "Pause animation" : "Play animation");
  }
  function frame(ms) {
    raf = 0;
    if (!playing || !visible) return;
    if (!t0) t0 = ms - tNow * 1000;
    tNow = ((ms - t0) / 1000) % LOOP;
    draw(tNow);
    raf = requestAnimationFrame(frame);
  }
  function kick() { t0 = 0; if (playing && visible && !raf) raf = requestAnimationFrame(frame); else if (!playing) draw(tNow); }
  elToggle.addEventListener("click", function () { playing = !playing; setToggle(); kick(); });
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (e) { visible = e[0].isIntersecting; kick(); }, { threshold: 0.05 }).observe(stage);
  }
  document.addEventListener("visibilitychange", function () { visible = !document.hidden; kick(); });
  function refresh() { readSkin(); resize(); draw(tNow); }
  if ("ResizeObserver" in window) new ResizeObserver(refresh).observe(stage); else window.addEventListener("resize", refresh);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { draw(tNow); });

  /* small hooks: seek to a time, restart, change skin (used to export stills and GIFs) */
  stage.introSeek = function (sec) { playing = false; tNow = sec; setToggle(); refresh(); };
  stage.introRestart = function () { tNow = 0; playing = true; setToggle(); kick(); };
  stage.introSkin = function (name) { stage.setAttribute("data-skin", name); refresh(); };

  setToggle(); refresh(); kick();
})();
