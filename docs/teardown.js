/* CAPRE teardown animation. Self-contained: no libraries, no network.
   An exploded stack of four plates, one per part of the search:
     01 counterfactual state, 02 validity, 03 proximity, 04 diversity.
   Each plate is pulled into a flat detail view, where the plain version of the part (navy)
   is swapped for the CAPRE version (teal). Three optional inputs drive the swaps:
   a graph rebuilds part 01, several learners rebuild part 02, a price table rebuilds 03 and 04.
   The same switches update the call and the math under the stage.
   Shapes are schematic. Nothing here is fitted to data. */
(function () {
  "use strict";
  var stage = document.getElementById("td-stage");
  if (!stage) return;
  var view = stage.querySelector(".td-view"), cv = view.querySelector("canvas"), ctx = cv.getContext("2d");
  var elCaption = document.getElementById("td-caption"), elToggle = document.getElementById("td-toggle");
  var build = document.getElementById("td-build");
  var rows = Array.prototype.slice.call(document.querySelectorAll(".td-in"));
  var modeEls = Array.prototype.slice.call(document.querySelectorAll(".td-mode-name"));
  var elPlans = document.getElementById("td-plans"), elPlansPy = document.getElementById("td-plans-py"), PLANS = {}, PLANS_PY = {};
  try { PLANS = JSON.parse(elPlans.getAttribute("data-plans")); } catch (e) { PLANS = {}; }
  try { PLANS_PY = JSON.parse(elPlans.getAttribute("data-plans-py")); } catch (e) { PLANS_PY = {}; }

  /* ---- clock ------------------------------------------------------------ */
  var LOOP = 31;
  var EX0 = 2.8, EX1 = 5.0, AS0 = 26.8, AS1 = 28.6;
  var PART_T = [5.2, 10.6, 16.0, 21.4], PART_LEN = 5.4;
  var NAMES = ["COUNTERFACTUAL STATE", "VALIDITY", "PROXIMITY", "DIVERSITY"];
  var SHORT = ["STATE", "VALIDITY", "PROXIMITY", "DIVERSITY"];
  var FORMULA = [
    ["c = x with any inputs changed", "x\u2032 = fitted equations( x, do(a) )"],
    ["f(c) lands across the decision line", "score(x\u2032) + \u03bb\u00b7\u03c3(x\u2032) \u2264 cutoff, inside the data"],
    ["smallest scaled |c \u2212 x|", "\u03a3 setup + price \u00b7 |\u0394 / sd|^\u03b3 \u2264 budget"],
    ["the nearest few answers", "rule: cheapest plan per kind of effort"]
  ];
  var CAPTIONS = [
    "Start with a model and data.",
    "That gives a plain search. Four parts.",
    "Bring a graph: levers move, and the graph carries the change.",
    "Bring several learners: clear the cutoff with a margin, inside the data.",
    "Bring a price table: least priced effort, within budget.",
    "The table also names kinds of effort: one plan from each.",
    "Bring all three: CAPRE."
  ];
  /* three optional inputs, the parts each one rebuilds, and what to say when it is switched */
  var INPUT_PARTS = [[0], [1], [2, 3]];
  var CAP_ON = [
    "With a graph: only causes move, and the change is carried forward.",
    "With several learners: clear the cutoff with a margin, inside the data.",
    "With a price table: least priced effort within budget, one plan per kind of effort."
  ];
  var CAP_OFF = [
    "Without a graph: any input can be edited.",
    "With one model: crossing the cutoff is enough.",
    "Without prices: shortest distance, nearest plans first."
  ];
  var SPEC = [
    { title: "Plain search", sub: "YOU BRING: A MODEL AND DATA",
      lines: ["Find a few changed inputs", "that flip the prediction,", "as close to the original as possible,", "the nearest ones first."] },
    { title: "CAPRE", sub: "YOU BRING: A GRAPH, LEARNERS, PRICES",
      lines: ["Find a few action plans", "that clear the cutoff with room to spare,", "at the least priced effort,", "one from each kind of effort."] }
  ];

  function clamp(v) { return v < 0 ? 0 : v > 1 ? 1 : v; }
  function seg(t, a, b) { return clamp((t - a) / (b - a)); }
  function ease(u) { return u * u * (3 - 2 * u); }
  function lerp(a, b, u) { return a + (b - a) * u; }
  function sgn(v) { return v < 0 ? -1 : 1; }
  function hex(h) {
    h = h.replace("#", ""); if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    var n = parseInt(h, 16); return [n >> 16 & 255, n >> 8 & 255, n & 255];
  }
  function rgba(c, a) { return "rgba(" + c[0] + "," + c[1] + "," + c[2] + "," + clamp(a).toFixed(3) + ")"; }
  function mix(a, b, u) { return [Math.round(lerp(a[0], b[0], u)), Math.round(lerp(a[1], b[1], u)), Math.round(lerp(a[2], b[2], u))]; }

  /* ---- layout ----------------------------------------------------------- */
  var W = 0, H = 0, dpr = 1, narrow = false, C = {};
  var sScale = 1, scx = 0, scy = 0, dS = 1, dx = 0, dy = 0, yaw = 0.5;
  var EL = 0.60, cosE = Math.cos(EL), sinE = Math.sin(EL), GAP = 0.74;
  var MONO = '"IBM Plex Mono", ui-monospace, Consolas, monospace';
  var SANS = '"DM Sans", "Segoe UI", system-ui, sans-serif';
  var SERIF = '"Libre Caslon Display", Georgia, serif';

  function readSkin() {
    var cs = getComputedStyle(stage);
    function v(n) { return hex(cs.getPropertyValue(n).trim()); }
    C = { bg: v("--s-bg"), ink: v("--s-ink"), muted: v("--s-muted"), plain: v("--s-plain"), capre: v("--s-capre"), alert: v("--s-alert") };
  }
  function resize() {
    var r = view.getBoundingClientRect();
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    W = r.width; H = r.height;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    narrow = W < 900;
    if (!narrow) {
      var ax = 300, aw = W - ax - 20, ah = H - 110;
      dS = Math.min(ah * 0.80, aw * 0.46);
      dx = ax + aw * 0.755 - dS / 2; dy = 34 + (ah - dS) / 2;
      sScale = Math.min(ah * 0.36, aw * 0.215);
      scx = ax + aw * 0.285; scy = 14 + ah * 0.52;
    } else {
      var bh = H - 118;
      sScale = Math.min(W * 0.20, bh * 0.135);
      scx = W * 0.54; scy = 10 + bh * 0.21;
      dS = Math.min(W - 64, bh * 0.44);
      dx = (W - dS) / 2 + 8; dy = bh * 0.47;
    }
  }
  function proj(u, v, z) {
    var X = u - 0.5, D = v - 0.5, c = Math.cos(yaw), s = Math.sin(yaw);
    var X1 = X * c - D * s, D1 = X * s + D * c;
    return [scx + X1 * sScale, scy - z * cosE * sScale - D1 * sinE * sScale];
  }
  function flat(u, v) { return [dx + u * dS, dy + (1 - v) * dS]; }

  /* ---- drawing helpers --------------------------------------------------- */
  function pathM(M, pts, close) {
    ctx.beginPath();
    for (var i = 0; i < pts.length; i++) { var p = M(pts[i][0], pts[i][1]); if (i) ctx.lineTo(p[0], p[1]); else ctx.moveTo(p[0], p[1]); }
    if (close) ctx.closePath();
  }
  function stroke(c, a, w, dash) {
    if (a <= 0.004) return;
    ctx.save(); ctx.lineJoin = "round"; ctx.lineCap = "round";
    if (dash) ctx.setLineDash(dash);
    ctx.strokeStyle = rgba(c, a); ctx.lineWidth = w; ctx.stroke(); ctx.restore();
  }
  /* One glowing stroke: a wide soft pass under a thin bright pass. */
  function glow(c, a, w) {
    if (a <= 0.004) return;
    ctx.save(); ctx.lineJoin = "round"; ctx.lineCap = "round";
    ctx.strokeStyle = rgba(c, a * 0.09); ctx.lineWidth = w * 4.2; ctx.stroke();
    ctx.shadowColor = rgba(c, 0.45); ctx.shadowBlur = 5;
    ctx.strokeStyle = rgba(c, a); ctx.lineWidth = w; ctx.stroke(); ctx.restore();
  }
  function disc(q, r, fill, fa, line, la, lw) {
    ctx.beginPath(); ctx.arc(q[0], q[1], r, 0, 6.2832);
    if (fill && fa > 0.004) { ctx.fillStyle = rgba(fill, fa); ctx.fill(); }
    if (line && la > 0.004) { ctx.strokeStyle = rgba(line, la); ctx.lineWidth = lw || 1.2; ctx.stroke(); }
  }
  function cross(q, r, c, a, w) {
    if (a <= 0.004) return;
    ctx.beginPath(); ctx.moveTo(q[0] - r, q[1] - r); ctx.lineTo(q[0] + r, q[1] + r);
    ctx.moveTo(q[0] - r, q[1] + r); ctx.lineTo(q[0] + r, q[1] - r);
    stroke(c, a, w);
  }
  function text(s, x, y, c, a, o) {
    if (a <= 0.02) return;
    o = o || {};
    ctx.save();
    ctx.font = o.font || ("600 10px " + MONO);
    if ("letterSpacing" in ctx) ctx.letterSpacing = o.ls || "0px";
    ctx.textAlign = o.align || "left"; ctx.textBaseline = o.base || "middle";
    if (o.rot) { ctx.translate(x, y); ctx.rotate(o.rot); x = 0; y = 0; }
    if (o.halo !== false) { ctx.lineJoin = "round"; ctx.lineWidth = 4; ctx.strokeStyle = rgba(C.bg, 0.9 * a); ctx.strokeText(s, x, y); }
    ctx.fillStyle = rgba(c, a); ctx.fillText(s, x, y);
    ctx.restore();
  }
  function fitFont(s, weight, size, family, maxW, ls) {
    ctx.save(); ctx.font = weight + " " + size + "px " + family;
    if ("letterSpacing" in ctx) ctx.letterSpacing = ls || "0px";
    var w = ctx.measureText(s).width; ctx.restore();
    if (w > maxW) size = Math.max(9, size * maxW / w);
    return weight + " " + size.toFixed(2) + "px " + family;
  }
  function capLabel(s, q, c, a, align) { text(s, q[0], q[1], c, a, { font: "600 9.5px " + MONO, ls: "1.1px", align: align || "left" }); }

  /* ---- part 01: counterfactual state ------------------------------------- */
  /* g = place in the flat feature vector (plain). d = place in the graph (CAPRE). */
  var NODES = [
    { id: "paydown", lab: "paydown",     g: [0.16, 0.66], d: [0.14, 0.76], k: "lever" },
    { id: "savings", lab: "savings",     g: [0.39, 0.66], d: [0.14, 0.24], k: "lever" },
    { id: "hours",   lab: "work hours",  g: [0.61, 0.66], d: [0.14, 0.50], k: "lever" },
    { id: "history", lab: "history",     g: [0.84, 0.66], d: [0.80, 0.88], k: "locked" },
    { id: "util",    lab: "utilization", g: [0.16, 0.34], d: [0.50, 0.62], k: "med" },
    { id: "cushion", lab: "cushion",     g: [0.39, 0.34], d: [0.50, 0.36], k: "med" },
    { id: "inq",     lab: "inquiries",   g: [0.61, 0.34], d: [0.40, 0.13], k: "count" },
    { id: "alerts",  lab: "alerts",      g: [0.84, 0.34], d: [0.68, 0.13], k: "count" }
  ];
  var OUT = [0.88, 0.50], HS = 0.043;
  var EDGES = [["paydown", "util"], ["hours", "util"], ["hours", "cushion"], ["savings", "cushion"], ["util", "cushion"],
               ["util", "Y"], ["cushion", "Y"], ["history", "Y"], ["paydown", "Y", true]];
  var EDITS = [["alerts", "util"], ["paydown", "inq"], ["cushion", "hours", "alerts"], ["savings", "history"]];
  function edgePts(e, pos) {
    var A = pos[e[0]], B = pos[e[1]], pts = [], i;
    if (e[2]) {                       /* long way round: a quadratic arc over the top */
      for (i = 2; i <= 22; i++) { var w = i / 24, m = 1 - w; pts.push([m * m * A[0] + 2 * m * w * 0.52 + w * w * B[0], m * m * A[1] + 2 * m * w * 1.02 + w * w * B[1]]); }
      return pts;
    }
    var ddx = B[0] - A[0], ddy = B[1] - A[1], L = Math.sqrt(ddx * ddx + ddy * ddy) || 1;
    return [[A[0] + ddx / L * 0.058, A[1] + ddy / L * 0.058], [B[0] - ddx / L * 0.064, B[1] - ddy / L * 0.064]];
  }
  function along(pts, w) {
    var f = w * (pts.length - 1), i = Math.min(pts.length - 2, Math.floor(f)), r = f - i;
    return [lerp(pts[i][0], pts[i + 1][0], r), lerp(pts[i][1], pts[i + 1][1], r)];
  }
  function glyphState(M, u, a, t, det) {
    var pos = {}, i, n, e = ease(u);
    for (i = 0; i < NODES.length; i++) { n = NODES[i]; pos[n.id] = [lerp(n.g[0], n.d[0], e), lerp(n.g[1], n.d[1], e)]; }
    pos.Y = OUT;
    var wa = a * seg(u, 0.35, 1), pa = a * seg(u, 0.85, 1);

    /* wires: what moves what */
    if (wa > 0.01) {
      for (i = 0; i < EDGES.length; i++) {
        var pts = edgePts(EDGES[i], pos);
        pathM(M, pts); stroke(C.capre, wa * 0.75, det ? 1.1 : 0.8);
        if (det) {
          var q1 = M(pts[pts.length - 1][0], pts[pts.length - 1][1]), q0 = M(pts[pts.length - 2][0], pts[pts.length - 2][1]);
          var ang = Math.atan2(q1[1] - q0[1], q1[0] - q0[0]);
          ctx.beginPath(); ctx.moveTo(q1[0] - 6 * Math.cos(ang - 0.42), q1[1] - 6 * Math.sin(ang - 0.42));
          ctx.lineTo(q1[0], q1[1]); ctx.lineTo(q1[0] - 6 * Math.cos(ang + 0.42), q1[1] - 6 * Math.sin(ang + 0.42));
          stroke(C.capre, wa * 0.75, 1.1);
        }
      }
    }
    /* the pulse: one lever is moved, the change is carried forward */
    var p = (t % 3.2) / 3.2, lever = Math.floor(t / 3.2) % 2 === 0 ? "paydown" : "hours";
    var env = seg(p, 0.04, 0.16) * (1 - seg(p, 0.90, 0.99));
    var w1 = seg(p, 0.20, 0.45), w2 = seg(p, 0.45, 0.68), w3 = seg(p, 0.68, 0.86);
    var runs = lever === "paydown"
      ? [["paydown", "util", w1], ["paydown", "Y", seg(p, 0.20, 0.68), true], ["util", "cushion", w2], ["util", "Y", w2], ["cushion", "Y", w3]]
      : [["hours", "util", w1], ["hours", "cushion", w1], ["util", "cushion", w2], ["util", "Y", w2], ["cushion", "Y", w3]];
    var lit = { util: seg(p, 0.43, 0.50), cushion: lever === "hours" ? seg(p, 0.43, 0.50) : seg(p, 0.66, 0.72), Y: seg(p, 0.66, 0.74) };
    lit[lever] = 1;

    /* outcome */
    if (wa > 0.01) {
      var oc = [], j;
      for (j = 0; j < 24; j++) oc.push([OUT[0] + 0.05 * Math.cos(j / 24 * 6.2832), OUT[1] + 0.05 * Math.sin(j / 24 * 6.2832)]);
      pathM(M, oc, true); ctx.fillStyle = rgba(C.bg, wa); ctx.fill();
      if (pa > 0.01) { ctx.fillStyle = rgba(C.capre, pa * env * 0.5 * (lit.Y || 0)); ctx.fill(); }
      glow(C.capre, wa, det ? 1.5 : 1);
      if (det) capLabel("DEFAULT", M(0.975, OUT[1] - 0.105), C.capre, wa, "right");
    }
    /* cells */
    var step = Math.floor(t / 0.9) % EDITS.length, fr = (t % 0.9) / 0.9, blink = Math.sqrt(Math.sin(Math.PI * fr));
    for (i = 0; i < NODES.length; i++) {
      n = NODES[i]; var c = pos[n.id];
      var tgt = n.k === "lever" || n.k === "med" ? C.capre : C.muted, col = mix(C.plain, tgt, u);
      pathM(M, [[c[0] - HS, c[1] - HS], [c[0] + HS, c[1] - HS], [c[0] + HS, c[1] + HS], [c[0] - HS, c[1] + HS]], true);
      ctx.fillStyle = rgba(C.bg, a); ctx.fill();
      if (EDITS[step].indexOf(n.id) >= 0) { ctx.fillStyle = rgba(C.plain, a * (1 - seg(u, 0, 0.5)) * blink * 0.8); ctx.fill(); }
      if (pa > 0.01 && lit[n.id]) { ctx.fillStyle = rgba(C.capre, pa * env * lit[n.id] * (n.k === "lever" ? 0.85 : 0.42)); ctx.fill(); }
      if (n.k === "locked" && u > 0.5) stroke(col, a, det ? 1.2 : 0.9, [3, 3]);
      else if (n.k === "lever") glow(col, a, lerp(det ? 1.2 : 0.9, det ? 1.9 : 1.3, u));
      else stroke(col, a, det ? 1.2 : 0.9);
      if (n.k === "count") { pathM(M, [[c[0] - HS * 1.55, c[1] - HS * 1.55], [c[0] + HS * 1.55, c[1] + HS * 1.55]]); stroke(C.alert, a * seg(u, 0.4, 1), det ? 1.6 : 1.1); }
      if (det) {
        var lp = M(c[0], c[1] - 0.078);
        text(n.lab, lp[0], lp[1], col, a, { font: "400 10px " + MONO, align: "center" });
      }
    }
    for (i = 0; i < runs.length && pa > 0.01; i++) {
      var w = runs[i][2];
      if (w <= 0 || w >= 1) continue;
      var pp = along(edgePts([runs[i][0], runs[i][1], runs[i][3]], pos), ease(w)), q = M(pp[0], pp[1]);
      disc(q, det ? 3.2 : 2, C.capre, pa * env);
    }
    if (det) {
      capLabel("LEVERS", M(0.14, 0.895), C.capre, wa, "center");
      capLabel("CARRIED", M(0.50, 0.725), C.capre, wa, "center");
      capLabel("NOT CAUSES", M(0.54, 0.228), C.alert, wa, "center");
      capLabel("ANY CELL CAN BE EDITED", M(0.5, 0.86), C.plain, a * (1 - seg(u, 0, 0.35)), "center");
    }
  }

  /* ---- parts 02 to 04 share one plane: debt paydown (u) by work hours (v) -- */
  var X0 = [0.22, 0.24];                     /* where the applicant stands */
  function G(u, v) { return u + v + 0.25 * u * v; }       /* higher is safer */
  var L_CUT = 0.74, L_MARGIN = 0.84;
  function contourPts(L) {
    var pts = [], top = Math.min(L, 1);
    for (var i = 0; i <= 40; i++) { var u = top * i / 40, v = (L - u) / (1 + 0.25 * u); if (v <= 1.0001 && v >= -0.0001) pts.push([u, v]); }
    return pts;
  }
  function hatch(M, L, c, a) {
    if (a <= 0.004) return;
    ctx.beginPath();
    for (var k = -0.84; k <= 0.85; k += 0.12) {
      var u0 = Math.max(0, k), u1 = Math.min(1, 1 + k);
      if (G(u1, u1 - k) < L) continue;
      var lo = u0, hi = u1;
      if (G(u0, u0 - k) < L) { for (var i = 0; i < 22; i++) { var m = (lo + hi) / 2; if (G(m, m - k) < L) lo = m; else hi = m; } }
      else hi = u0;
      var p0 = M(hi, hi - k), p1 = M(u1, u1 - k);
      ctx.moveTo(p0[0], p0[1]); ctx.lineTo(p1[0], p1[1]);
    }
    stroke(c, a, 0.8);
  }
  function xMark(M, a, det) {
    var q = M(X0[0], X0[1]);
    disc(q, det ? 3.6 : 2.2, C.ink, a);
    if (det) text("x", q[0] - 11, q[1] + 10, C.ink, a, { font: "600 12px " + MONO, align: "center" });
  }
  var SUP = (function () {                    /* a fixed scatter of past applicants */
    var s = 11, o = [];
    function r() { s = (s * 16807) % 2147483647; return s / 2147483647; }
    for (var i = 0; i < 62; i++) { var an = r() * 6.2832, q = Math.sqrt(r()) * 0.93; o.push([0.42 + 0.40 * q * Math.cos(an), 0.44 + 0.38 * q * Math.sin(an)]); }
    return o;
  })();
  var ELL = (function () { var o = []; for (var i = 0; i < 48; i++) o.push([0.42 + 0.40 * Math.cos(i / 48 * 6.2832), 0.44 + 0.38 * Math.sin(i / 48 * 6.2832)]); return o; })();

  function glyphValid(M, u, a, t, det) {
    var i, lineC = mix(C.plain, C.alert, u), partC = mix(C.plain, C.capre, u);
    hatch(M, lerp(L_CUT, L_MARGIN, ease(u)), partC, a * 0.22);
    for (i = 0; i < SUP.length && u > 0.01; i++) disc(M(SUP[i][0], SUP[i][1]), det ? 1.5 : 1, C.muted, a * u * 0.55);
    pathM(M, ELL, true); stroke(C.muted, a * u * 0.75, det ? 1 : 0.8, [2, 4]);
    pathM(M, contourPts(L_CUT)); glow(lineC, a, det ? 1.7 : 1.2);
    pathM(M, contourPts(L_MARGIN)); stroke(C.capre, a * u, det ? 1.3 : 1, [5, 4]);
    /* the move */
    var E = [lerp(0.37, 0.44, ease(u)), lerp(0.38, 0.50, ease(u))], qe = M(E[0], E[1]);
    pathM(M, [X0, E]); glow(partC, a, det ? 1.6 : 1.1);
    disc(qe, det ? 4.6 : 2.6, C.bg, a, partC, a, det ? 1.8 : 1.2);
    cross(M(0.52, 0.26), det ? 4.5 : 2.6, C.alert, a * u, det ? 1.5 : 1);
    cross(M(0.92, 0.22), det ? 4.5 : 2.6, C.alert, a * u, det ? 1.5 : 1);
    xMark(M, a, det);
    if (det) {
      capLabel("DECISION LINE", M(0.645, 0.045), C.plain, a * (1 - seg(u, 0.3, 0.5)), "right");
      capLabel("CUTOFF", M(0.645, 0.045), C.alert, a * seg(u, 0.5, 0.7), "right");
      capLabel("MARGIN", M(0.805, 0.045), C.capre, a * u);
      capLabel("PAST APPLICANTS", M(0.37, 0.125), C.muted, a * u, "center");
      capLabel("FLIPPED", M(0.70, 0.80), C.plain, a * (1 - seg(u, 0.3, 0.5)), "center");
      capLabel("PASSES", M(0.70, 0.80), C.capre, a * seg(u, 0.5, 0.7), "center");
    }
  }

  function ring(L, g, ra, rb, q0, q1) {
    var pts = [], sc = Math.pow(L, 1 / g);
    for (var i = 0; i <= 26; i++) {
      var th = lerp(q0, q1, i / 26), c = Math.cos(th), s = Math.sin(th);
      if (Math.abs(c) < 1e-9) c = 0; if (Math.abs(s) < 1e-9) s = 0;
      pts.push([X0[0] + ra * sc * sgn(c) * Math.pow(Math.abs(c), 2 / g), X0[1] + rb * sc * sgn(s) * Math.pow(Math.abs(s), 2 / g)]);
    }
    return pts;
  }
  function glyphProx(M, u, a, t, det) {
    var e = ease(u), g = lerp(1, 1.25, e), ra = lerp(0.15, 0.21, e), rb = lerp(0.15, 0.17, e), L, i;
    var breathe = 1 + 0.035 * Math.sin(t * 1.9) * (1 - u);
    for (L = 1; L <= 3; L++) {
      pathM(M, ring(L * breathe, g, ra, rb, Math.PI / 2, 2 * Math.PI)); stroke(C.plain, a * (1 - seg(u, 0, 0.7)) * 0.85, det ? 1.1 : 0.8);
      pathM(M, ring(L * breathe, g, ra, rb, 0, Math.PI / 2));
      if (L === 3) glow(mix(C.plain, C.alert, u), a, lerp(det ? 1.1 : 0.8, det ? 2 : 1.4, u));
      else stroke(mix(C.plain, C.capre, u), a * 0.85, det ? 1.1 : 0.8);
    }
    /* walls: these levers may only go up */
    var wa = a * seg(u, 0.3, 1);
    if (wa > 0.004) {
      pathM(M, [X0, [1, X0[1]]]); stroke(C.ink, wa, det ? 1.3 : 1);
      pathM(M, [X0, [X0[0], 1]]); stroke(C.ink, wa, det ? 1.3 : 1);
      ctx.beginPath();
      for (i = 1; i <= 12; i++) {
        var a0 = M(X0[0] + 0.06 * i, X0[1]), a1 = M(X0[0] + 0.06 * i - 0.03, X0[1] - 0.04);
        var b0 = M(X0[0], X0[1] + 0.06 * i), b1 = M(X0[0] - 0.04, X0[1] + 0.06 * i - 0.03);
        ctx.moveTo(a0[0], a0[1]); ctx.lineTo(a1[0], a1[1]); ctx.moveTo(b0[0], b0[1]); ctx.lineTo(b1[0], b1[1]);
      }
      stroke(C.muted, wa * 0.7, 0.8);
    }
    xMark(M, a, det);
    if (det) {
      capLabel("EQUAL DISTANCE", M(0.50, 0.53), C.plain, a * (1 - seg(u, 0.3, 0.5)));
      capLabel("BUDGET", M(0.52, 0.53), C.alert, a * seg(u, 0.5, 0.7));
      capLabel("NOT ALLOWED", M(0.62, 0.115), C.muted, wa, "center");
    }
  }

  var NEAR = [[0.36, 0.37], [0.33, 0.40], [0.39, 0.34]];        /* the nearest few: near-copies */
  var PICKS = [[0.38, 0.44], [0.22, 0.60], [0.58, 0.24]];       /* both, hours only, paydown only */
  var CANDS = [[0.64, 0.24], [0.70, 0.24], [0.22, 0.64], [0.52, 0.42], [0.38, 0.52], [0.50, 0.36], [0.44, 0.52]];
  function glyphDiv(M, u, a, t, det) {
    var i, e = ease(u), P = [], col = mix(C.plain, C.capre, u);
    pathM(M, contourPts(L_CUT)); stroke(mix(C.plain, C.alert, u), a * 0.4, det ? 1.2 : 0.9);
    pathM(M, contourPts(L_MARGIN)); stroke(C.capre, a * u * 0.35, 1, [5, 4]);
    pathM(M, ring(3, 1.25, 0.21, 0.17, 0, Math.PI / 2)); stroke(C.alert, a * u * 0.6, det ? 1.3 : 1, [1, 4]);
    /* lanes: one kind of effort each */
    if (u > 0.01) {
      pathM(M, [[X0[0], X0[1] - 0.036], [1, X0[1] - 0.036], [1, X0[1] + 0.036], [X0[0], X0[1] + 0.036]], true);
      ctx.fillStyle = rgba(C.capre, a * u * 0.11); ctx.fill();
      pathM(M, [[X0[0] - 0.036, X0[1]], [X0[0] + 0.036, X0[1]], [X0[0] + 0.036, 1], [X0[0] - 0.036, 1]], true);
      ctx.fillStyle = rgba(C.capre, a * u * 0.11); ctx.fill();
      for (i = 0; i < CANDS.length; i++) disc(M(CANDS[i][0], CANDS[i][1]), det ? 2.5 : 1.5, C.capre, a * u * 0.5);
    }
    for (i = 0; i < 3; i++) {
      var wob = 0.006 * Math.sin(t * 2.1 + i * 2.1) * (1 - u);
      P.push([lerp(NEAR[i][0] + wob, PICKS[i][0], e), lerp(NEAR[i][1] - wob, PICKS[i][1], e)]);
      pathM(M, [X0, P[i]]); stroke(col, a * (1 - 0.6 * u) * 0.8, det ? 1.2 : 0.9);
    }
    for (i = 0; i < 3; i++) {
      var q = M(P[i][0], P[i][1]);
      disc(q, lerp(det ? 4.6 : 2.6, det ? 6.2 : 3.4, u), C.bg, a, col, a, lerp(det ? 1.6 : 1.1, det ? 2.2 : 1.4, u));
      if (u > 0.5) disc(q, det ? 2 : 1.1, C.capre, a * seg(u, 0.5, 1));
    }
    xMark(M, a, det);
    if (det) {
      var ca = a * seg(u, 0.6, 1);
      capLabel("PAYDOWN ONLY", M(0.60, 0.165), C.capre, ca, "center");
      capLabel("HOURS ONLY", M(0.275, 0.60), C.capre, ca);
      capLabel("BOTH", M(0.415, 0.447), C.capre, ca);
      capLabel("DECISION LINE", M(0.645, 0.045), C.plain, a * 0.75 * (1 - seg(u, 0.3, 0.5)), "right");
      capLabel("CUTOFF", M(0.645, 0.045), C.alert, a * 0.75 * seg(u, 0.5, 0.7), "right");
      capLabel("MARGIN", M(0.805, 0.045), C.capre, ca * 0.75);
      capLabel("BUDGET", M(0.60, 0.50), C.alert, ca * 0.75);
      capLabel("NEAR-COPIES", M(0.45, 0.40), C.plain, a * (1 - seg(u, 0, 0.3)));
    }
  }
  var GLYPH = [glyphState, glyphValid, glyphProx, glyphDiv];

  /* ---- state: either the timed loop, or the switches ------------------------ */
  function autoState(t) {
    var st = { t: t, morph: [], focus: [] }, k;
    st.yaw = 0.50 + 0.09 * Math.sin((t / LOOP) * 6.2832);
    st.fade = Math.min(seg(t, 0, 0.7), 1 - seg(t, LOOP - 0.9, LOOP - 0.1));
    st.explode = ease(seg(t, EX0, EX1)) * (1 - ease(seg(t, AS0, AS1)));
    for (k = 0; k < 4; k++) {
      var p0 = PART_T[k];
      st.focus[k] = ease(seg(t, p0, p0 + 0.5)) * (1 - ease(seg(t, p0 + PART_LEN - 0.4, p0 + PART_LEN)));
      st.morph[k] = seg(t, p0 + 1.5, p0 + 3.1);
    }
    st.bookA = seg(t, 0.4, 1.3) * (1 - seg(t, PART_T[0] - 0.7, PART_T[0] - 0.1));
    st.bookZ = seg(t, AS0 + 0.2, AS0 + 1.1);
    st.cap = CAPTIONS[t < EX0 ? 0 : t < PART_T[0] ? 1 : t >= AS0 ? 6 : 2 + Math.min(3, Math.floor((t - PART_T[0]) / PART_LEN))];
    st.on = [st.morph[0] > 0.5, st.morph[1] > 0.5, st.morph[2] > 0.5];
    st.active = st.focus[0] > 0.5 ? 0 : st.focus[1] > 0.5 ? 1 : (st.focus[2] > 0.5 || st.focus[3] > 0.5) ? 2 : -1;
    return st;
  }
  var man = { on: [0, 0, 0], morph: [0, 0, 0, 0], focus: [0, 0, 0, 0], last: 0, since: 0, clock: 0 };
  function toward(v, target, step) { return v < target ? Math.min(target, v + step) : Math.max(target, v - step); }
  function manualState(dt) {
    var k, part = INPUT_PARTS[man.last][0];
    if (man.last === 2 && (man.since % 8) >= 4) part = 3;
    man.clock += Math.min(dt, 0.1); man.since += dt;
    for (k = 0; k < 4; k++) {
      man.morph[k] = toward(man.morph[k], man.on[k < 2 ? k : 2], dt / 1.2);
      man.focus[k] = toward(man.focus[k], k === part ? 1 : 0, dt / 0.45);
    }
    return {
      t: man.clock, yaw: 0.50 + 0.09 * Math.sin(man.clock * 0.2), fade: 1, explode: 1,
      morph: man.morph.slice(), focus: man.focus.map(ease), bookA: 0, bookZ: 0,
      cap: man.on[man.last] ? CAP_ON[man.last] : CAP_OFF[man.last],
      on: [!!man.on[0], !!man.on[1], !!man.on[2]], active: man.last
    };
  }

  /* ---- frame ------------------------------------------------------------- */
  var lastCap = "", lastKey = "";
  function render(st) {
    var t = st.t, fade = st.fade, explode = st.explode, focus = st.focus, morph = st.morph, k, i, fAny = 0;
    yaw = st.yaw;
    var gap = lerp(0.10, GAP, explode);
    for (k = 0; k < 4; k++) fAny = Math.max(fAny, focus[k]);

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.globalAlpha = fade;

    /* the stack, bottom plate first */
    var corners = [], zs = [];
    for (k = 0; k < 4; k++) { zs[k] = (k - 1.5) * gap; corners[k] = [proj(0, 0, zs[k]), proj(1, 0, zs[k]), proj(1, 1, zs[k]), proj(0, 1, zs[k])]; }
    for (k = 0; k < 4; k++) {
      var cs = corners[k], pa = lerp(1, 0.34 + 0.66 * focus[k], fAny), pc = mix(C.plain, C.capre, morph[k]);
      if (k > 0) {                         /* guides between this plate and the one below */
        ctx.beginPath();
        for (i = 0; i < 4; i++) { ctx.moveTo(corners[k - 1][i][0], corners[k - 1][i][1]); ctx.lineTo(cs[i][0], cs[i][1]); }
        stroke(C.muted, 0.5 * explode, 0.8, [2, 4]);
      }
      ctx.beginPath(); for (i = 0; i < 4; i++) { if (i) ctx.lineTo(cs[i][0], cs[i][1]); else ctx.moveTo(cs[i][0], cs[i][1]); } ctx.closePath();
      ctx.fillStyle = rgba(C.bg, 0.90); ctx.fill();
      ctx.fillStyle = rgba(pc, 0.035 * pa); ctx.fill();
      glow(pc, 0.9 * pa, 1.2);
      ctx.save(); ctx.clip();
      (function (z) { GLYPH[k](function (u, v) { return proj(u, v, z); }, morph[k], pa, t, false); })(zs[k]);
      ctx.restore();
      /* part number at the left corner */
      var left = cs[0]; for (i = 1; i < 4; i++) if (cs[i][0] < left[0]) left = cs[i];
      text(("0" + (k + 1)) + (narrow ? "" : " " + SHORT[k]), left[0] - 10, left[1], pc, explode * pa, { font: "600 10px " + MONO, ls: "1.2px", align: "right" });
    }

    /* the callout from the plate in focus to its detail view */
    for (k = 0; k < 4; k++) {
      if (focus[k] <= 0.004) continue;
      var f = focus[k], cs2 = corners[k], u2 = seg(morph[k], 0.3, 0.7), pc2 = mix(C.plain, C.capre, morph[k]);
      var pick = cs2[0];
      for (i = 1; i < 4; i++) { if (narrow ? cs2[i][1] > pick[1] : cs2[i][0] > pick[0]) pick = cs2[i]; }
      ctx.beginPath(); ctx.moveTo(pick[0], pick[1]); ctx.lineTo(dx, dy);
      ctx.moveTo(pick[0], pick[1]); if (narrow) ctx.lineTo(dx + dS, dy); else ctx.lineTo(dx, dy + dS);
      stroke(C.muted, 0.55 * f, 0.8, [2, 4]);

      ctx.save(); ctx.globalAlpha = fade * f;
      ctx.beginPath(); ctx.rect(dx, dy, dS, dS);
      ctx.fillStyle = rgba(C.bg, 1); ctx.fill(); ctx.fillStyle = rgba(pc2, 0.03); ctx.fill();
      glow(pc2, 0.9, 1.2);
      ctx.beginPath();                      /* register ticks at the corners */
      [[dx, dy, -1, -1], [dx + dS, dy, 1, -1], [dx + dS, dy + dS, 1, 1], [dx, dy + dS, -1, 1]].forEach(function (c) {
        ctx.moveTo(c[0] + c[2] * 4, c[1]); ctx.lineTo(c[0] + c[2] * 11, c[1]); ctx.moveTo(c[0], c[1] + c[3] * 4); ctx.lineTo(c[0], c[1] + c[3] * 11);
      });
      stroke(C.muted, 0.8, 0.8);
      ctx.save(); ctx.beginPath(); ctx.rect(dx, dy, dS, dS); ctx.clip();
      GLYPH[k](flat, morph[k], 1, t, true);
      ctx.restore();
      var head = "DETAIL 0" + (k + 1) + " \u00b7 " + (narrow ? SHORT[k] : NAMES[k]);
      text(head, dx, dy - 17, C.ink, 1, { font: fitFont(head, 600, 10.5, MONO, dS - 62, "1.4px"), ls: "1.4px" });
      text("PLAIN", dx + dS, dy - 17, C.plain, 1 - u2, { font: "600 11px " + MONO, ls: "1px", align: "right" });
      text("CAPRE", dx + dS, dy - 17, C.capre, u2, { font: "600 11px " + MONO, ls: "1px", align: "right" });
      if (k > 0) {
        text("debt paydown \u2192", dx + dS / 2, dy + dS + 14, C.muted, 1, { font: "400 10.5px " + MONO, align: "center" });
        text("work hours \u2192", dx - 13, dy + dS / 2, C.muted, 1, { font: "400 10.5px " + MONO, align: "center", rot: -Math.PI / 2 });
      }
      var fy = dy + dS + (k > 0 ? 36 : 20);
      text(FORMULA[k][0], dx, fy, C.plain, 1 - u2, { font: fitFont(FORMULA[k][0], 400, 12, MONO, dS) });
      text(FORMULA[k][1], dx, fy, C.capre, u2, { font: fitFont(FORMULA[k][1], 600, 12, MONO, dS) });
      ctx.restore();
    }

    /* bookends: what the assembled thing does, in one sentence */
    for (k = 0; k < 2; k++) {
      var al = k ? st.bookZ : st.bookA; if (al <= 0.01) continue;
      var sp = SPEC[k], col = k ? C.capre : C.plain, y0 = dy + dS * 0.17, tx = dx + 6;
      text(sp.title, tx, y0, C.ink, al, { font: fitFont(sp.title, 400, Math.round(dS * 0.165), SERIF, dS - 12, "-1px"), base: "alphabetic", ls: "-1px" });
      text(sp.sub, tx, y0 + dS * 0.075, col, al, { font: fitFont(sp.sub, 600, 10, MONO, dS - 12, "1.5px"), ls: "1.5px" });
      for (i = 0; i < 4; i++) {
        var yy = y0 + dS * 0.215 + i * dS * 0.118;
        text("0" + (i + 1), tx, yy, col, al, { font: "600 10.5px " + MONO, ls: "1px" });
        text(sp.lines[i], tx + 32, yy, C.ink, al, { font: fitFont(sp.lines[i], 400, Math.max(13.5, Math.min(18, dS * 0.05)), SANS, dS - 40) });
      }
    }
    ctx.globalAlpha = 1;

    /* caption, switches, the call and the math */
    if (st.cap !== lastCap) { elCaption.textContent = st.cap; lastCap = st.cap; }
    var key = (st.on[0] ? "1" : "0") + (st.on[1] ? "1" : "0") + (st.on[2] ? "1" : "0");
    if (key + st.active !== lastKey) {
      var mode = st.on[0] ? (st.on[2] ? "causal_priced" : "causal_unpriced") : (st.on[2] ? "flat_priced" : "flat_unpriced");
      rows.forEach(function (row) {
        var n = +row.getAttribute("data-input");
        row.setAttribute("aria-pressed", st.on[n] ? "true" : "false");
        row.classList.toggle("is-active", n === st.active);
      });
      [stage, build].forEach(function (el) {
        if (!el) return;
        el.setAttribute("data-graph", st.on[0] ? "on" : "off");
        el.setAttribute("data-learners", st.on[1] ? "on" : "off");
        el.setAttribute("data-prices", st.on[2] ? "on" : "off");
      });
      modeEls.forEach(function (el) { el.textContent = mode; });
      if (elPlans && PLANS[key]) elPlans.textContent = PLANS[key].plans;
      if (elPlansPy && PLANS_PY[key]) elPlansPy.textContent = PLANS_PY[key].plans;
      lastKey = key + st.active;
    }
  }

  /* ---- playback ---------------------------------------------------------- */
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var manual = reduce, playing = !reduce, visible = true, tNow = 0, lastMs = 0, raf = 0;
  if (reduce) { man.on = [1, 1, 1]; man.last = 2; }
  function setToggle() {
    var label = manual ? (reduce ? "Reset" : "Replay") : playing ? "Pause" : "Play";
    elToggle.textContent = label;
    elToggle.setAttribute("aria-label", label + " animation");
  }
  function once() { render(manual ? manualState(reduce ? 30 : 0) : autoState(tNow)); }
  function frame(ms) {
    raf = 0;
    if (!visible) return;
    var dt = lastMs ? Math.min(0.25, (ms - lastMs) / 1000) : 0; lastMs = ms;
    if (manual) render(manualState(dt));
    else if (playing) { tNow = (tNow + dt) % LOOP; render(autoState(tNow)); }
    else return;
    raf = requestAnimationFrame(frame);
  }
  function kick() {
    lastMs = 0;
    if (visible && !raf && !reduce && (manual || playing)) raf = requestAnimationFrame(frame);
    else if (!raf) once();
  }
  elToggle.addEventListener("click", function () {
    if (manual && reduce) { man.on = [1, 1, 1]; man.last = 2; }
    else if (manual) { manual = false; playing = true; tNow = 0; }
    else playing = !playing;
    setToggle(); kick();
  });
  rows.forEach(function (row) {
    row.addEventListener("click", function () {
      var n = +row.getAttribute("data-input");
      if (!manual) {                        /* pick up from whatever the loop was showing */
        var st = autoState(tNow);
        man.on = [st.on[0] ? 1 : 0, st.on[1] ? 1 : 0, st.on[2] ? 1 : 0];
        man.morph = [man.on[0], man.on[1], man.on[2], man.on[2]];
        man.focus = [0, 0, 0, 0]; man.clock = tNow; manual = true;
      }
      man.on[n] = man.on[n] ? 0 : 1; man.last = n; man.since = 0;
      setToggle(); kick();
    });
  });
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (e) { visible = e[0].isIntersecting; kick(); }, { threshold: 0.05 }).observe(view);
  }
  document.addEventListener("visibilitychange", function () { visible = !document.hidden; kick(); });
  function refresh() { readSkin(); resize(); once(); }
  if ("ResizeObserver" in window) new ResizeObserver(refresh).observe(view); else window.addEventListener("resize", refresh);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(once);

  /* small hooks for exporting stills: seek the loop, or set the three switches */
  stage.tdSeek = function (sec) { manual = false; playing = false; tNow = sec; setToggle(); refresh(); };
  stage.tdSet = function (g, l, p, last) {
    manual = true; man.on = [g ? 1 : 0, l ? 1 : 0, p ? 1 : 0]; man.last = last || 0; man.since = 0;
    man.morph = [man.on[0], man.on[1], man.on[2], man.on[2]]; man.focus = [0, 0, 0, 0];
    setToggle(); readSkin(); resize(); render(manualState(30));
  };

  setToggle(); refresh(); kick();
})();

/* Partial-graph tier tabs (#td-tiers): selection follows focus, hidden="until-found" + beforematch sync. */
(function () {
  "use strict";
  var root = document.getElementById("td-tiers");
  if (!root) return;
  var tablist = root.querySelector('[role="tablist"]');
  var tabs = Array.prototype.slice.call(root.querySelectorAll('[role="tab"]'));
  var panels = Array.prototype.slice.call(root.querySelectorAll('[role="tabpanel"]'));
  if (!tablist || !tabs.length || tabs.length !== panels.length) return;

  function selectTab(idx, focusTab) {
    idx = (idx + tabs.length) % tabs.length;
    for (var i = 0; i < tabs.length; i++) {
      var on = i === idx;
      tabs[i].setAttribute("aria-selected", on ? "true" : "false");
      tabs[i].setAttribute("tabindex", on ? "0" : "-1");
      tabs[i].toggleAttribute("focusgroupstart", on);
      if (on) {
        panels[i].removeAttribute("hidden");
        panels[i].setAttribute("tabindex", "0");
      } else {
        panels[i].hidden = "until-found";
        panels[i].removeAttribute("tabindex");
      }
    }
    if (focusTab) tabs[idx].focus();
    if (tabs[idx].scrollIntoView) {
      try {
        tabs[idx].scrollIntoView({ block: "nearest", inline: "nearest", container: "nearest" });
      } catch (e) {
        tabs[idx].scrollIntoView({ block: "nearest", inline: "nearest" });
      }
    }
  }

  tabs.forEach(function (tab, idx) {
    tab.addEventListener("click", function () { selectTab(idx, false); });
  });

  tablist.addEventListener("keydown", function (e) {
    var cur = tabs.indexOf(document.activeElement);
    if (cur < 0) return;
    var next = -1;
    if (e.key === "ArrowRight") next = cur + 1;
    else if (e.key === "ArrowLeft") next = cur - 1;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = tabs.length - 1;
    if (next >= 0) {
      e.preventDefault();
      selectTab(next, true);
    }
  });

  root.addEventListener("beforematch", function (e) {
    for (var i = 0; i < panels.length; i++) {
      if (panels[i] === e.target || panels[i].contains(e.target)) {
        selectTab(i, false);
        break;
      }
    }
  });

  if (typeof CSS !== "undefined" && CSS.supports && !CSS.supports("animation-timeline", "scroll()") && "IntersectionObserver" in window) {
    var first = tablist.firstElementChild, last = tablist.lastElementChild;
    if (first && last) {
      var obs = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          tablist.classList.toggle(entry.target === first ? "more-start" : "more-end", entry.intersectionRatio < 1);
        });
      }, { root: tablist, threshold: 1, rootMargin: "1px" });
      obs.observe(first);
      obs.observe(last);
    }
  }
})();

/* R | Python call switcher (#td-build), interactive pipeline stage nodes (#td-pipeline-fig), and Expand/Collapse all (#reference). */
(function () {
  "use strict";
  var build = document.getElementById("td-build");
  if (build) {
    var langBtns = Array.prototype.slice.call(build.querySelectorAll("[data-call-lang]"));
    langBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        var lang = btn.getAttribute("data-call-lang");
        build.setAttribute("data-call-lang", lang);
        langBtns.forEach(function (b) {
          b.setAttribute("aria-pressed", b === btn ? "true" : "false");
        });
      });
    });
  }

  var pipeNodes = Array.prototype.slice.call(document.querySelectorAll(".td-pipe-node[data-stage]"));
  var specRows = Array.prototype.slice.call(document.querySelectorAll(".td-spec-table tbody tr"));
  function highlightStage(num) {
    var target = document.getElementById("spec-stage-" + num);
    if (!target) return;
    specRows.forEach(function (r) { r.classList.toggle("is-lit", r === target); });
    if (target.scrollIntoView) target.scrollIntoView({ block: "nearest" });
  }
  pipeNodes.forEach(function (node) {
    var stageNum = node.getAttribute("data-stage");
    node.setAttribute("tabindex", "0");
    node.setAttribute("role", "button");
    node.setAttribute("aria-description", "Highlights specification row below");
    node.addEventListener("click", function () { highlightStage(stageNum); });
    node.addEventListener("keydown", function (e) {
      if (e.key === "Enter") highlightStage(stageNum);
      else if (e.key === " ") e.preventDefault();
    });
    node.addEventListener("keyup", function (e) {
      if (e.key === " ") highlightStage(stageNum);
    });
  });

  var refSection = document.getElementById("reference");
  if (refSection) {
    function toggleAll(btn, container) {
      var expand = btn.getAttribute("aria-expanded") !== "true";
      Array.prototype.forEach.call(container.querySelectorAll(":scope > details"), function (d) {
        d.open = expand;
      });
    }
    if ("CommandEvent" in window) {
      document.addEventListener("command", function (e) {
        if (e.command === "--toggle-all") toggleAll(e.source, e.target);
      }, true);
    }
    if (!(typeof HTMLButtonElement !== "undefined" && Object.hasOwn && Object.hasOwn(HTMLButtonElement.prototype, "commandForElement"))) {
      var expBtn = refSection.querySelector('[command="--toggle-all"]');
      if (expBtn) {
        expBtn.addEventListener("click", function (e) {
          if (e.defaultPrevented) return;
          toggleAll(expBtn, refSection);
        });
      }
    }
    document.addEventListener("toggle", function (e) {
      if (!e.target || e.target.parentElement !== refSection || e.target.tagName !== "DETAILS") return;
      var btn = refSection.querySelector(':scope .td-ref-head [command="--toggle-all"]');
      if (!btn) return;
      var items = refSection.querySelectorAll(":scope > details");
      var allOpen = Array.prototype.every.call(items, function (d) { return d.open; });
      btn.setAttribute("aria-expanded", allOpen ? "true" : "false");
    }, true);
  }
})();
