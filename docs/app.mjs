// ============================================================================
// CAPRE Minimalist Primer:
//   Part 01 (<details>): Six-Application Credit Thought Experiment (highlighting File 04)
//   Part 02: Collision-Free Two-Pathway Credit & Loan Default Causal Diagram
//   Part 03: Unified Dynamic Spring-Lattice DiCE & Isochrone Lab
//   Part 04: King & Zeng Model-Agreement & Historical-Overlap Chart
// ============================================================================

import { FALLBACK_COHORT } from "./fallback_cohort.mjs";

const SVG_NS = "http://www.w3.org/2000/svg";
const HAS_NATIVE_FOCUSGROUP = typeof HTMLElement !== "undefined" && Object.hasOwn(HTMLElement.prototype, "focusGroup");
const VALID_WARD_MODES = new Set(["observed", "flat_unpriced", "flat_priced", "flat_locked_priced", "causal_priced"]);
const VALID_RAYS = new Set(["capre", "proxy"]);
const VALID_SHEET_VIEWS = new Set(["flat", "warped"]);

function svgEl(tag, attrs = {}, text = null) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    el.setAttribute(k, String(v));
  }
  if (text !== null) el.textContent = text;
  return el;
}

// Debounced URL query sync triggered strictly by user actions (never on load)
let urlSyncTimer = null;
const urlState = new URLSearchParams(window.location.search);

function writeHistoryUrl() {
  try {
    const qs = urlState.toString();
    const next = `${window.location.pathname}${qs ? `?${qs}` : ""}${window.location.hash}`;
    window.history.replaceState(null, "", next);
  } catch {
    // Ignore sandboxed history limits
  }
}

function scheduleUrlSync(updates, immediate = false) {
  for (const [k, v] of Object.entries(updates)) {
    if (v === null || v === undefined) urlState.delete(k);
    else urlState.set(k, String(v));
  }
  if (urlSyncTimer) {
    clearTimeout(urlSyncTimer);
    urlSyncTimer = null;
  }
  if (immediate) {
    writeHistoryUrl();
  } else {
    urlSyncTimer = setTimeout(() => {
      urlSyncTimer = null;
      writeHistoryUrl();
    }, 200);
  }
}

function wireSlider(inputEl, outEl, fmt = (v) => v.toFixed(2), unitLabel = "") {
  if (!inputEl) return;
  const sync = () => {
    const val = Number(inputEl.value);
    inputEl.style.setProperty("--attr-min", inputEl.min || "0");
    inputEl.style.setProperty("--attr-max", inputEl.max || "100");
    inputEl.style.setProperty("--control-value", String(val));
    const formatted = fmt(val);
    if (outEl) outEl.textContent = formatted;
    inputEl.setAttribute("aria-valuetext", unitLabel ? `${formatted} ${unitLabel}` : formatted);
  };
  sync();
  inputEl.addEventListener("input", sync);
}

function initPrintSupport() {
  let closedDetails = [];
  let hiddenPanels = [];
  window.addEventListener("beforeprint", () => {
    closedDetails = Array.from(document.querySelectorAll("details:not([open])"));
    closedDetails.forEach((d) => {
      d.open = true;
    });
    hiddenPanels = Array.from(document.querySelectorAll('[role="tabpanel"][hidden]'));
    hiddenPanels.forEach((p) => p.removeAttribute("hidden"));
  });
  window.addEventListener("afterprint", () => {
    closedDetails.forEach((d) => {
      d.open = false;
    });
    hiddenPanels.forEach((p) => p.setAttribute("hidden", "until-found"));
    closedDetails = [];
    hiddenPanels = [];
  });
}

function formatActions(actions) {
  const entries = Object.entries(actions || {});
  if (!entries.length) return "No feasible plan";
  const formatEntry = (k, rawVal) => {
    const v = Number(rawVal);
    switch (k) {
      case "auto_paydown_usd":
        return `Paydown \u2192 $${v.toFixed(0)}/mo`;
      case "savings_transfer_usd":
        return `Reserve \u2192 $${v.toFixed(0)}/mo`;
      case "extra_work_hours":
        return `Work hrs \u2192 ${v.toFixed(0)}h/wk`;
      case "credit_history_years":
        return `File age \u2192 ${v.toFixed(1)}y`;
      case "revolving_util_pct":
        return `Util \u2192 ${v.toFixed(1)}%`;
      case "cushion_months":
        return `Liquid res. \u2192 ${v.toFixed(2)}m`;
      case "hard_inquiries_12m":
        return `Inquiries \u2192 ${v.toFixed(0)}`;
      case "overdraft_alerts_12m":
        return `App alerts \u2192 ${v.toFixed(0)}`;
      default:
        return `${k} \u2192 ${v.toFixed(1)}`;
    }
  };
  return entries.map(([k, v]) => formatEntry(k, v)).join(" · ");
}

// Part 01 Disclosure: Six-Application Underwriting Thought Experiment Table
function initWardTable(data) {
  const tbody = document.getElementById("ward-tbody");
  const summaryEl = document.getElementById("ward-summary");
  const tauSpan = document.getElementById("tau-display");
  const revealChk = document.getElementById("reveal-oracle");
  const buttons = Array.from(document.querySelectorAll("button[data-ward-mode]"));
  if (!tbody || !summaryEl) return;

  const tau = Number(data.meta?.threshold_tau || 0.3562);
  const focusBed = data.model_dependence_rays?.focus_bed || "File 04 \u00b7 Small-Business Loan";
  if (tauSpan) tauSpan.textContent = `${(tau * 100).toFixed(1)}%`;

  const rawMode = urlState.get("wmode");
  let currentMode = VALID_WARD_MODES.has(rawMode) ? rawMode : "observed";
  if (urlState.get("rev") === "1" && revealChk) revealChk.checked = true;
  if (currentMode !== "observed" || urlState.get("rev") === "1") {
    const parentDetails = document.getElementById("ward-thought-experiment");
    if (parentDetails) parentDetails.open = true;
  }

  const render = (syncUrl = false) => {
    buttons.forEach((b) => b.setAttribute("aria-pressed", b.dataset.wardMode === currentMode ? "true" : "false"));
    if (syncUrl) {
      scheduleUrlSync({
        wmode: currentMode === "observed" ? null : currentMode,
        rev: revealChk?.checked ? "1" : null
      });
    }
    const showTruth = Boolean(revealChk?.checked);
    tbody.innerHTML = "";

    let nFlipped = 0;
    let nOracleHelped = 0;
    let nProxy = 0;
    let nLocked = 0;
    const patients = data.ward_patients || [];

    for (const p of patients) {
      const isFocusStay = p.bed_label === focusBed || p.id === "F4";
      const tr = document.createElement("tr");
      if (isFocusStay) tr.className = "is-focus-stay";
      const th = document.createElement("th");
      th.scope = "row";
      th.textContent = isFocusStay ? "File 04 \u00b7 Maya" : p.bed_label;
      tr.appendChild(th);

      const f = p.factual;
      const tdBase = document.createElement("td");
      tdBase.textContent = `Util ${f.revolving_util_pct.toFixed(0)}% · Res ${f.cushion_months.toFixed(1)}m · ${f.hard_inquiries_12m.toFixed(0)} inq / ${f.overdraft_alerts_12m.toFixed(0)} alerts`;
      tr.appendChild(tdBase);

      const tdEdit = document.createElement("td");
      const tdPred = document.createElement("td");
      const tdCost = document.createElement("td");
      const tdOracle = document.createElement("td");
      const tdFinding = document.createElement("td");

      if (currentMode === "observed") {
        tdEdit.textContent = "None (baseline)";
        tdPred.innerHTML = `<span class="factual-val">${(p.model_risk_before * 100).toFixed(1)}%</span>`;
        tdCost.textContent = "0.00";
        tdOracle.innerHTML = showTruth ? `<span class="factual-val">${(p.oracle_risk_before * 100).toFixed(1)}%</span>` : "?";
        tdFinding.textContent = "Flagged above cutoff";
      } else {
        const m = p.modes[currentMode];
        const preRisk = m?.model_risk_before ?? p.model_risk_before;
        if (m && m.flipped) {
          nFlipped += 1;
          if (m.used_proxy) nProxy += 1;
          if (m.used_locked) nLocked += 1;
          const validHelp = m.oracle_risk_after <= tau && !m.used_locked && !m.used_proxy;
          if (validHelp) nOracleHelped += 1;

          tdEdit.innerHTML = `<span class="hypothetical-val">${formatActions(m.actions)}</span>`;
          tdPred.textContent = `${(preRisk * 100).toFixed(1)}% \u2192 ${(m.model_risk_after * 100).toFixed(1)}%`;
          tdCost.textContent = m.used_locked ? "+\u221e (locked)" : m.cost.toFixed(2);
          tdOracle.innerHTML = showTruth
            ? `<strong>${(p.oracle_risk_before * 100).toFixed(1)}% \u2192 ${(m.oracle_risk_after * 100).toFixed(1)}%</strong>`
            : "?";

          if (m.used_proxy) {
            tdFinding.innerHTML = `<span class="tag-trap">Recording shortcut</span>`;
          } else if (m.used_locked) {
            tdFinding.innerHTML = `<span class="tag-trap">Rewrote balance sheet</span>`;
          } else if (!showTruth) {
            tdFinding.innerHTML = `<span class="tag-safe">Valid cash-flow levers</span>`;
          } else if (m.oracle_risk_after <= tau) {
            tdFinding.innerHTML = `<span class="tag-safe">Lowered true risk &le; ${(tau * 100).toFixed(1)}%</span>`;
          } else if (m.oracle_risk_after < p.oracle_risk_before - 1e-4) {
            tdFinding.textContent = "Partial true drop";
          } else {
            tdFinding.textContent = "No true risk drop";
          }
        } else {
          const capreFlipped = Boolean(p.modes?.causal_priced?.flipped);
          tdEdit.textContent = "No clearing plan";
          tdPred.textContent = `${(preRisk * 100).toFixed(1)}%`;
          tdCost.textContent = "> 5.00";
          tdOracle.textContent = showTruth ? `${(p.oracle_risk_before * 100).toFixed(1)}%` : "?";
          tdFinding.textContent =
            currentMode === "flat_locked_priced" && capreFlipped
              ? "Missed mediated relief"
              : "Exceeds monthly budget";
        }
      }

      tr.append(tdEdit, tdPred, tdCost, tdOracle, tdFinding);
      tbody.appendChild(tr);
    }

    const total = patients.length;
    const nInvalid = nProxy + nLocked;
    const notes = {
      observed: `All ${total} flagged applications sit above the ${(tau * 100).toFixed(1)}% underwriting cutoff, including Maya's File 04. Choose a search rule above to inspect what it proposes.`,
      flat_unpriced: `${nFlipped} of ${total} scores cleared the cutoff; ${nLocked} rewrote locked utilization or reserve balances directly and ${nProxy} altered inquiry or alert counts.`,
      flat_priced: `${nFlipped} of ${total} scores cleared the cutoff; ${nProxy} exploited inquiry or banking-alert shortcuts (including File 04)${showTruth ? `, clearing the true default cutoff on ${nOracleHelped} of ${total} files` : ""}.`,
      flat_locked_priced: `${nFlipped} of ${total} scores cleared the cutoff (${nInvalid} invalid edits). Holding utilization and liquid reserve fixed during search omits indirect balance-sheet relief.`,
      causal_priced: `${nFlipped} of ${total} scores cleared the cutoff with ${nInvalid} shortcuts${showTruth ? `, clearing the true default cutoff within budget on ${nOracleHelped} of ${total} files (and lowering true risk on all ${total})` : " via principal paydown and reserve transfers"}.`
    };
    summaryEl.textContent = notes[currentMode] || "";
  };

  buttons.forEach((b) => {
    b.addEventListener("click", () => {
      currentMode = b.dataset.wardMode;
      render(true);
    });
  });
  if (revealChk) revealChk.addEventListener("change", () => render(true));
  render(false);
}

function rectBorderPoint(cx, cy, halfW, halfH, targetX, targetY) {
  const dx = targetX - cx;
  const dy = targetY - cy;
  if (Math.abs(dx) < 1e-6 && Math.abs(dy) < 1e-6) return { x: cx, y: cy };
  const scaleX = Math.abs(dx) > 1e-6 ? halfW / Math.abs(dx) : Infinity;
  const scaleY = Math.abs(dy) > 1e-6 ? halfH / Math.abs(dy) : Infinity;
  const t = Math.min(scaleX, scaleY);
  return { x: cx + dx * t, y: cy + dy * t };
}

// Part 02: Collision-Free Cubic Bezier Causal Diagram
function initInteractiveDAG() {
  const svg = document.getElementById("dag-svg");
  const pillEl = document.getElementById("node-quad-pill");
  const titleEl = document.getElementById("node-inspector-title");
  const descEl = document.getElementById("node-inspector-desc");
  if (!svg || svg.childElementCount > 0) return;

  const halfW = 72;
  const halfH = 19;
  const nodes = [
    { id: "u_dist", label: "Cash-flow fragility (U)", x: 88, y: 204, pill: "Unmeasured common cause", trap: false, kind: "latent", desc: "Latent household or business cash-flow strain raises revolving utilization, drains liquid reserves, triggers rate-shopping inquiries and low-balance alerts, and directly elevates default risk." },
    { id: "budget", label: "Paydown & reserve", x: 276, y: 78, pill: "Causal lever · Shared setup", trap: false, kind: "lever", desc: "Automated monthly principal paydown and emergency-reserve transfers share one household budget setup cost, lowering revolving utilization and building liquid cushion." },
    { id: "hours", label: "Extra work hours", x: 276, y: 144, pill: "Causal lever · Rising effort", trap: false, kind: "lever", desc: "Verified overtime or secondary shift hours lower utilization and add liquid cushion, with steeper convex effort as weekly hours climb." },
    { id: "age", label: "Credit-file age", x: 276, y: 232, pill: "Causal factor · Calendar-locked", trap: false, kind: "locked", desc: "Age of the oldest credit line has a direct causal path to repayment stability, yet calendar history cannot be lengthened during underwriting review." },
    { id: "proxy", label: "Inquiries & alerts", x: 276, y: 306, pill: "Recording count · Non-causal", trap: true, kind: "proxy", desc: "Twelve-month credit-bureau inquiries and banking-app low-balance alerts reflect cash-flow strain. Inexpensive to mute on paper, with zero causal path to loan default." },
    { id: "med", label: "Utilization & reserve", x: 462, y: 134, pill: "Causal mediator · Auto-updated", trap: false, kind: "mediator", desc: "Revolving card utilization and liquid reserve months sit between upstream cash-flow actions and default. Locked against direct edits, updated automatically when paydown, transfers or work hours change." },
    { id: "def", label: "12m loan default", x: 578, y: 212, pill: "Underwriting outcome target", trap: false, kind: "outcome", desc: "Twelve-month loan default risk evaluated on upstream causal ancestors after propagating borrower cash-flow plans through the mediator equations." }
  ];

  const edges = [
    { u: "u_dist", v: "med", type: "conf", ctrls: [[210, 190], [345, 184]] },
    { u: "u_dist", v: "def", type: "conf", ctrls: [[185, 268], [468, 268]] },
    { u: "u_dist", v: "proxy", type: "proxy", ctrls: [[132, 298], [176, 306]] },
    { u: "budget", v: "med", type: "causal", ctrls: null },
    { u: "budget", v: "def", type: "causal", ctrls: [[430, 56], [545, 96]] },
    { u: "hours", v: "med", type: "causal", ctrls: null },
    { u: "med", v: "def", type: "causal", ctrls: null },
    { u: "age", v: "def", type: "causal", ctrls: null }
  ];

  const defs = svgEl("defs");
  for (const [id, color] of [["arr-teal", "#075d65"], ["arr-rust", "#a83a10"], ["arr-muted", "#8d9490"]]) {
    const marker = svgEl("marker", {
      id,
      viewBox: "0 0 10 10",
      refX: "9",
      refY: "5",
      markerWidth: "8",
      markerHeight: "8",
      markerUnits: "userSpaceOnUse",
      orient: "auto-start-reverse"
    });
    marker.appendChild(svgEl("path", { d: "M 0 1.5 L 9.5 5 L 0 8.5 z", fill: color }));
    defs.appendChild(marker);
  }
  svg.appendChild(defs);

  const nodeMap = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const edgeEls = edges.map((e) => {
    const nu = nodeMap[e.u];
    const nv = nodeMap[e.v];
    const aimStart = e.ctrls ? { x: e.ctrls[0][0], y: e.ctrls[0][1] } : nv;
    const aimEnd = e.ctrls ? { x: e.ctrls[1][0], y: e.ctrls[1][1] } : nu;
    const p0 = rectBorderPoint(nu.x, nu.y, halfW, halfH, aimStart.x, aimStart.y);
    const p3 = rectBorderPoint(nv.x, nv.y, halfW + 2, halfH + 2, aimEnd.x, aimEnd.y);
    const d = e.ctrls
      ? `M ${p0.x.toFixed(1)} ${p0.y.toFixed(1)} C ${e.ctrls[0][0]} ${e.ctrls[0][1]}, ${e.ctrls[1][0]} ${e.ctrls[1][1]}, ${p3.x.toFixed(1)} ${p3.y.toFixed(1)}`
      : `M ${p0.x.toFixed(1)} ${p0.y.toFixed(1)} L ${p3.x.toFixed(1)} ${p3.y.toFixed(1)}`;
    const baseStroke = e.type === "proxy" ? "#c98b72" : e.type === "conf" ? "#a3aaa6" : "#8d9490";
    const path = svgEl("path", {
      d,
      fill: "none",
      stroke: baseStroke,
      "stroke-width": "1.35",
      "stroke-dasharray": e.type === "conf" || e.type === "proxy" ? "5,4" : "none",
      "marker-end": e.type === "proxy" ? "url(#arr-rust)" : "url(#arr-muted)"
    });
    svg.appendChild(path);
    return { ...e, el: path, baseStroke };
  });

  const selectNode = (n) => {
    pillEl.textContent = n.pill;
    pillEl.classList.toggle("is-trap", n.trap);
    titleEl.textContent = n.label;
    descEl.textContent = n.desc;

    edgeEls.forEach((e) => {
      const touched = e.u === n.id || e.v === n.id;
      if (touched) {
        const isProxy = e.type === "proxy" || n.trap;
        e.el.setAttribute("stroke", isProxy ? "#a83a10" : "#075d65");
        e.el.setAttribute("stroke-width", "2.25");
        e.el.setAttribute("marker-end", isProxy ? "url(#arr-rust)" : "url(#arr-teal)");
      } else {
        e.el.setAttribute("stroke", e.baseStroke);
        e.el.setAttribute("stroke-width", "1.3");
        e.el.setAttribute("marker-end", e.type === "proxy" ? "url(#arr-rust)" : "url(#arr-muted)");
      }
    });

    svg.querySelectorAll(".dag-node-group").forEach((g) => {
      const active = g.dataset.id === n.id;
      g.setAttribute("aria-pressed", active ? "true" : "false");
      g.querySelector("rect").setAttribute("stroke-width", active ? "2.3" : "1.2");
    });
  };

  for (const n of nodes) {
    const g = svgEl("g", {
      class: "dag-node-group",
      "data-id": n.id,
      tabindex: "0",
      role: "button",
      "aria-pressed": "false",
      "aria-label": n.label
    });
    const fillMap = {
      lever: "#edf3ef",
      proxy: "#fbefe8",
      outcome: "#e7f4ec",
      latent: "#f5f6f2",
      mediator: "#ffffff",
      locked: "#ffffff",
      collider: "#f5f6f2"
    };
    const strokeMap = {
      lever: "#075d65",
      proxy: "#a83a10",
      outcome: "#1f7a46",
      latent: "#656c68",
      mediator: "#17365d",
      locked: "#656c68",
      collider: "#656c68"
    };
    g.appendChild(
      svgEl("rect", {
        x: n.x - halfW,
        y: n.y - halfH,
        width: halfW * 2,
        height: halfH * 2,
        rx: n.kind === "latent" ? 19 : 3,
        fill: fillMap[n.kind] || "#ffffff",
        stroke: strokeMap[n.kind] || "#242a29",
        "stroke-width": "1.2",
        "stroke-dasharray": n.kind === "latent" ? "4,3" : "none"
      })
    );
    g.appendChild(
      svgEl(
        "text",
        {
          x: n.x,
          y: n.y + 4,
          "text-anchor": "middle",
          "font-family": "DM Sans, sans-serif",
          "font-size": "11.5",
          "font-weight": n.kind === "lever" || n.kind === "proxy" || n.kind === "outcome" ? "600" : "400",
          fill: "#242a29"
        },
        n.label
      )
    );
    g.addEventListener("click", () => selectNode(n));
    g.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        selectNode(n);
      }
    });
    svg.appendChild(g);
  }

  selectNode(nodes[1]);
}

function buildAxisGrid(minVal, maxVal, count) {
  const step = (maxVal - minVal) / (count - 1);
  const pts = [];
  for (let i = 0; i < count; i++) {
    const val = minVal + i * step;
    if (Math.abs(val) > step * 0.32) pts.push(val);
  }
  pts.push(0);
  pts.sort((a, b) => a - b);
  return pts;
}

// Part 03: Unified Interactive Spring-Lattice DiCE & Isochrone Lab
function initElasticSheet() {
  const svg = document.getElementById("svg-elastic-sheet");
  const stiffSlider = document.getElementById("sl-sheet-stiff");
  const budgetSlider = document.getElementById("sl-sheet-budget");
  if (!svg || !stiffSlider || !budgetSlider) return;

  const viewBtns = Array.from(document.querySelectorAll("button[data-sheet-view]"));
  const scmCheck = document.getElementById("chk-elastic-scm");
  const resetBtn = document.getElementById("reset-puck-btn");
  const copyBtn = document.getElementById("copy-view-btn");
  const presetBtns = Array.from(document.querySelectorAll("button[data-puck-preset]"));
  const srLive = document.getElementById("elastic-sr-live");

  const elRuler = document.getElementById("el-ruler");
  const elEffort = document.getElementById("el-effort");
  const elBar = document.getElementById("el-tension-bar");
  const elDrop = document.getElementById("el-causal-drop");
  const elVerdict = document.getElementById("el-verdict");

  const clampSlider = (el, raw) => {
    const num = Number(raw);
    if (!Number.isFinite(num) || !el) return;
    el.value = String(Math.min(Number(el.max), Math.max(Number(el.min), num)));
  };

  // Restore optional URL parameters
  const rawView = urlState.get("view");
  let viewMode = VALID_SHEET_VIEWS.has(rawView) ? rawView : "flat";
  if (urlState.has("stiff")) clampSlider(stiffSlider, urlState.get("stiff"));
  if (urlState.has("bud")) clampSlider(budgetSlider, urlState.get("bud"));
  if (urlState.has("scm") && scmCheck) scmCheck.checked = urlState.get("scm") !== "0";

  wireSlider(stiffSlider, document.getElementById("val-sheet-stiff"), (v) => v.toFixed(2), "overtime stiffness");
  wireSlider(budgetSlider, document.getElementById("val-sheet-budget"), (v) => v.toFixed(2), "effort units");

  const reducedMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  const c1 = 0.85;
  const gamma1 = 1.15;
  const gamma2 = 1.55;
  const kappa = 0.45;
  const proxyEffort = 0.55;
  const needCausalDrop = 0.21;

  // Four credit-recourse candidate routes for File 04, all at exact ruler distance 1.000 from x = (0, 0)
  const CANDIDATES = [
    { id: "P", u: 0.97, v: 0.243, title: "P · Paydown-led plan", color: "#075d65", labelDx: 12, labelDy: 15, anchor: "start" },
    { id: "PR", u: 0.80, v: 0.60, title: "P+R · Paydown + reserve", color: "#1f7a46", labelDx: 12, labelDy: -9, anchor: "start" },
    { id: "H", u: 0.18, v: 0.984, title: "H · Overtime-heavy plan", color: "#8a6d3b", labelDx: 12, labelDy: -8, anchor: "start" },
    { id: "S", u: 0.00, v: -1.00, title: "S · Fewer alerts & inquiries", color: "#a83a10", labelDx: 14, labelDy: 4, anchor: "start" }
  ];

  let warpAlpha = viewMode === "warped" ? 1.0 : 0.0;
  let warpVel = 0.0;
  let c2 = Number(stiffSlider.value);
  let dispC2 = c2;
  let dispC2Vel = 0.0;
  let budget = Number(budgetSlider.value);
  let dispBudget = budget;
  let dispBudgetVel = 0.0;
  let useScm = Boolean(scmCheck?.checked);
  let scmAlpha = useScm ? 1.0 : 0.0;
  let scmVel = 0.0;

  let puckU = CANDIDATES[0].u;
  let puckV = CANDIDATES[0].v;
  let initialPreset = "P";
  const rawPreset = urlState.get("preset");
  if (rawPreset) {
    const matchedPreset = CANDIDATES.find((c) => c.id === rawPreset);
    if (matchedPreset) {
      puckU = matchedPreset.u;
      puckV = matchedPreset.v;
      initialPreset = matchedPreset.id;
    }
  }
  if (urlState.has("pu") && urlState.has("pv")) {
    const rawPU = Number(urlState.get("pu"));
    const rawPV = Number(urlState.get("pv"));
    if (Number.isFinite(rawPU) && Number.isFinite(rawPV)) {
      puckU = Math.max(-0.35, Math.min(2.70, rawPU));
      puckV = Math.max(-1.08, Math.min(1.22, rawPV));
      const matched = CANDIDATES.find((c) => Math.hypot(puckU - c.u, puckV - c.v) < 0.03);
      initialPreset = matched ? matched.id : null;
    }
  }

  let puckVU = 0.0;
  let puckVV = 0.0;
  let goalU = puckU;
  let goalV = puckV;
  let isDragging = false;
  let pointerRawScreen = null;

  const uMin = -1.35, uMax = 6.20;
  const vMin = -1.18, vMax = 1.65;
  const uGrid = buildAxisGrid(uMin, uMax, 29);
  const vGrid = buildAxisGrid(vMin, vMax, 16);
  const NU = uGrid.length;
  const NV = vGrid.length;

  const flatScreen = (u, v) => ({ x: 236 + u * 130, y: 236 - v * 130 });
  const warpedScreen = (u, v, stiff2) => {
    const ox = 236;
    const oy = 292;
    const zScale = 114;
    const zu = Math.sign(u) * Math.sqrt(c1 * Math.pow(Math.abs(u), gamma1));
    if (v >= 0) {
      const zv = Math.sqrt(stiff2 * Math.pow(v, gamma2));
      return { x: ox + zu * zScale, y: oy - zv * zScale };
    }
    return { x: ox + zu * zScale, y: oy - v * 90 };
  };

  const sheetPoint = (u, v) => {
    const pf = flatScreen(u, v);
    const pw = warpedScreen(u, v, dispC2);
    const baseX = pf.x * (1 - warpAlpha) + pw.x * warpAlpha;
    const baseY = pf.y * (1 - warpAlpha) + pw.y * warpAlpha;

    const mag = Math.abs(puckU) + Math.abs(puckV);
    if (mag < 0.02) return { x: baseX, y: baseY };

    const origY = 236 * (1 - warpAlpha) + 292 * warpAlpha;
    const pNowF = flatScreen(puckU, puckV);
    const pNowW = warpedScreen(puckU, puckV, dispC2);
    const puckRawX = pNowF.x * (1 - warpAlpha) + pNowW.x * warpAlpha;
    const puckRawY = pNowF.y * (1 - warpAlpha) + pNowW.y * warpAlpha;

    const distSq = (u - puckU) ** 2 + (v - puckV) ** 2;
    const influence = Math.exp(-distSq / 0.22);
    const pullX = (puckRawX - 236) * 0.09 * influence;
    const pullY = (puckRawY - origY) * (puckV > 0 ? 0.12 * Math.min(1.7, dispC2 / 2.2) : 0.07) * influence;
    return { x: baseX + pullX, y: baseY + pullY };
  };

  // Causal drop coefficients: when mediator propagation is off, overtime/reserve's mediated path (aV) vanishes
  // and paydown retains only its direct principal-reduction component (0.125 vs 0.180)
  const causalWeights = (medAlpha) => ({
    aU: 0.125 + 0.055 * medAlpha,
    aV: 0.20 * medAlpha
  });

  const evaluateState = (u, v, stiff2, bud, medAlpha) => {
    const ruler = Math.hypot(u, v);
    if (ruler < 0.02) {
      return {
        ruler: 0,
        effort: 0,
        causalDrop: 0,
        usesNonCausal: false,
        isMirage: false,
        clearsCausal: false,
        withinBudget: true,
        verdict: "At baseline File 04 x (flagged)"
      };
    }
    const posU = Math.max(0, u);
    const posV = Math.max(0, v);
    const usesNonCausal = v < -0.04;
    const varU = c1 * Math.pow(Math.abs(u), gamma1);
    const varV = v >= 0 ? stiff2 * Math.pow(posV, gamma2) : proxyEffort * Math.pow(-v, 1.1);
    const setup = Math.abs(u) > 0.02 || posV > 0.02 ? kappa : 0;
    const effort = setup + varU + varV;
    const { aU, aV } = causalWeights(medAlpha);
    const causalDrop = Math.min(0.38, aU * posU + aV * posV);
    const obsMirageDrop = v < 0 ? Math.min(0.36, aU * posU + 0.25 * (-v)) : causalDrop;
    const clearsCausal = causalDrop >= needCausalDrop;
    const isMirage = v < 0 && obsMirageDrop >= needCausalDrop && !clearsCausal;
    const withinBudget = effort <= bud && !usesNonCausal;

    let verdict = medAlpha < 0.5 && posV > 0.15 ? "Mediators fixed: indirect relief blocked" : "Still in flagged region Y";
    if (isMirage) {
      verdict = causalDrop < 0.005 ? "Score shortcut only (0.0 pp true safety)" : "Score crosses; true drop short of Y'";
    } else if (usesNonCausal) {
      verdict = "Alters non-causal inquiry/alert count";
    } else if (clearsCausal && withinBudget) {
      verdict = "Walkable causal route into Y'";
    } else if (clearsCausal && !withinBudget) {
      verdict = "Reaches Y', exceeds monthly budget";
    } else if (effort > bud) {
      verdict = "Exceeds monthly budget";
    }
    return { ruler, effort, causalDrop, usesNonCausal, isMirage, clearsCausal, withinBudget, verdict };
  };

  // Build SVG layers once
  const defs = svgEl("defs");
  const clip = svgEl("clipPath", { id: "clip-elastic" });
  clip.appendChild(svgEl("rect", { x: 54, y: 18, width: 744, height: 392 }));
  defs.appendChild(clip);
  for (const [id, col] of [
    ["el-arr-teal", "#075d65"],
    ["el-arr-green", "#1f7a46"],
    ["el-arr-gold", "#8a6d3b"],
    ["el-arr-rust", "#a83a10"]
  ]) {
    const m = svgEl("marker", {
      id,
      viewBox: "0 0 10 10",
      refX: "8.5",
      refY: "5",
      markerWidth: "7",
      markerHeight: "7",
      markerUnits: "userSpaceOnUse",
      orient: "auto-start-reverse"
    });
    m.appendChild(svgEl("path", { d: "M 0 1.5 L 9 5 L 0 8.5 z", fill: col }));
    defs.appendChild(m);
  }
  svg.appendChild(defs);

  const stageG = svgEl("g", { "clip-path": "url(#clip-elastic)" });
  const safeZonePath = svgEl("path", { fill: "#e6f2ed", stroke: "none" });
  const mirageZonePath = svgEl("path", { fill: "#fbefe8", stroke: "#c98b72", "stroke-width": "1.2", "stroke-dasharray": "5,4" });
  stageG.appendChild(safeZonePath);
  stageG.appendChild(mirageZonePath);

  const hLines = vGrid.map((vg) =>
    svgEl("path", {
      fill: "none",
      stroke: Math.abs(vg) < 1e-4 ? "#8d9490" : vg < 0 ? "#e6ded7" : "#d8ddd9",
      "stroke-width": Math.abs(vg) < 1e-4 ? "1.35" : "0.95",
      "stroke-dasharray": vg < -0.01 ? "3,3" : "none"
    })
  );
  const vLines = uGrid.map((ug) =>
    svgEl("path", {
      fill: "none",
      stroke: Math.abs(ug) < 1e-4 ? "#8d9490" : "#d8ddd9",
      "stroke-width": Math.abs(ug) < 1e-4 ? "1.35" : "0.95"
    })
  );
  hLines.forEach((p) => stageG.appendChild(p));
  vLines.forEach((p) => stageG.appendChild(p));

  const budgetFillPath = svgEl("path", { fill: "rgba(8, 126, 139, 0.08)", stroke: "#075d65", "stroke-width": "1.65" });
  const diceCirclePath = svgEl("path", { fill: "none", stroke: "#656c68", "stroke-width": "1.25", "stroke-dasharray": "5,4" });
  const causalBoundaryPath = svgEl("path", { fill: "none", stroke: "#1f7a46", "stroke-width": "2.4" });
  stageG.appendChild(budgetFillPath);
  stageG.appendChild(diceCirclePath);
  stageG.appendChild(causalBoundaryPath);

  const haloAttrs = {
    "paint-order": "stroke",
    stroke: "rgba(255, 255, 255, 0.88)",
    "stroke-width": "3.2",
    "stroke-linejoin": "round"
  };
  const safeLabel = svgEl("text", { "font-family": "Libre Caslon Display, serif", "font-size": "17", fill: "#1f7a46", ...haloAttrs }, "Safer causal region (Y')");
  const mirageLabel = svgEl("text", { "font-family": "DM Sans, sans-serif", "font-size": "11.5", fill: "#a83a10", ...haloAttrs }, "Score-only shortcut zone (fewer alerts & inquiries)");
  const rulerRingLabel = svgEl("text", { "font-family": "DM Sans, sans-serif", "font-size": "11", fill: "#656c68", ...haloAttrs }, "1.0-unit feature circle");
  const budgetRingLabel = svgEl("text", { "font-family": "DM Sans, sans-serif", "font-size": "11.5", "font-weight": "600", fill: "#075d65", ...haloAttrs }, "Monthly effort limit");
  stageG.append(safeLabel, mirageLabel, rulerRingLabel, budgetRingLabel);

  const markerById = { P: "url(#el-arr-teal)", PR: "url(#el-arr-green)", H: "url(#el-arr-gold)", S: "url(#el-arr-rust)" };
  const candidateEls = CANDIDATES.map((c) => {
    const ray = svgEl("line", {
      stroke: c.color,
      "stroke-width": "1.8",
      "stroke-dasharray": c.id === "S" ? "5,4" : "none",
      "marker-end": markerById[c.id],
      opacity: "0.86"
    });
    const dot = svgEl("circle", {
      r: "6.5",
      fill: "#ffffff",
      stroke: c.color,
      "stroke-width": "2.2",
      class: "elastic-target-dot"
    });
    const txt = svgEl(
      "text",
      {
        "font-family": "DM Sans, sans-serif",
        "font-size": "11.5",
        "font-weight": "600",
        fill: c.color,
        "text-anchor": c.anchor,
        ...haloAttrs
      },
      c.title
    );
    dot.addEventListener("click", () => moveToPreset(c.id, true));
    stageG.append(ray, dot, txt);
    return { ...c, ray, dot, txt };
  });

  const pointerGuideLine = svgEl("line", { stroke: "#8a6d3b", "stroke-width": "1.1", "stroke-dasharray": "3,3", opacity: "0" });
  const springCoilPath = svgEl("path", { fill: "none", stroke: "#075d65", "stroke-width": "2.1", "stroke-linejoin": "round" });
  const originDot = svgEl("circle", { r: "5.5", fill: "#242a29" });
  const originLabel = svgEl("text", { "font-family": "DM Sans, sans-serif", "font-size": "12", "font-weight": "600", fill: "#242a29", "text-anchor": "end", ...haloAttrs }, "File 04 (x)");

  const puckGroup = svgEl("g", {
    id: "puck-handle",
    class: "drag-handle",
    tabindex: "0",
    role: "button",
    "aria-label": "Applicant file puck handle. Drag, press Enter to cycle routes, or use arrow keys to move across the elastic surface."
  });
  const puckHalo = svgEl("circle", { r: "16", fill: "rgba(7, 93, 101, 0.12)", class: "puck-ring" });
  const puckCore = svgEl("circle", { r: "9.5", fill: "#075d65", stroke: "#ffffff", "stroke-width": "2.2" });
  const puckGlyph = svgEl("text", { y: "3.5", "text-anchor": "middle", "font-family": "IBM Plex Mono, monospace", "font-size": "9.5", "font-weight": "600", fill: "#ffffff" }, "x'");
  puckGroup.append(puckHalo, puckCore, puckGlyph);

  stageG.append(pointerGuideLine, springCoilPath, originDot, originLabel, puckGroup);
  svg.appendChild(stageG);

  svg.appendChild(svgEl("rect", { x: 54, y: 18, width: 744, height: 392, fill: "none", stroke: "#dcded5", "stroke-width": "1" }));
  svg.appendChild(svgEl("text", { x: 426, y: 428, "text-anchor": "middle", "font-family": "DM Sans, sans-serif", "font-size": "12", fill: "#656c68" }, "Automated principal paydown & shared budget reserve \u2192"));
  svg.appendChild(svgEl("text", { x: 20, y: 214, "text-anchor": "middle", "font-family": "DM Sans, sans-serif", "font-size": "12", fill: "#656c68", transform: "rotate(-90 20 214)" }, "\u2190 Fewer alerts & inquiries (recording only) | Extra work hours \u2192"));

  const buildSpringPath = (x0, y0, x1, y1) => {
    const dx = x1 - x0;
    const dy = y1 - y0;
    const len = Math.hypot(dx, dy);
    if (len < 10) return `M ${x0.toFixed(1)} ${y0.toFixed(1)} L ${x1.toFixed(1)} ${y1.toFixed(1)}`;
    const ux = dx / len;
    const uy = dy / len;
    const nx = -uy;
    const ny = ux;
    const coils = 9;
    const amp = Math.max(3.2, Math.min(7.5, 95 / (len + 8)));
    let d = `M ${x0.toFixed(1)} ${y0.toFixed(1)}`;
    const lead = 8;
    const body = Math.max(4, len - 2 * lead);
    d += ` L ${(x0 + ux * lead).toFixed(1)} ${(y0 + uy * lead).toFixed(1)}`;
    for (let k = 0; k < coils * 2; k++) {
      const frac = (k + 0.5) / (coils * 2);
      const sign = k % 2 === 0 ? 1 : -1;
      const bx = x0 + ux * (lead + body * frac) + nx * sign * amp;
      const by = y0 + uy * (lead + body * frac) + ny * sign * amp;
      d += ` L ${bx.toFixed(1)} ${by.toFixed(1)}`;
    }
    d += ` L ${x1.toFixed(1)} ${y1.toFixed(1)}`;
    return d;
  };

  const polyPath = (uvList, close = false) => {
    const d = uvList
      .map(([u, v], idx) => {
        const p = sheetPoint(u, v);
        return `${idx === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`;
      })
      .join(" ");
    return close ? `${d} Z` : d;
  };

  const syncSheetUrl = (immediate = false) => {
    const matched = CANDIDATES.find((c) => Math.hypot(goalU - c.u, goalV - c.v) < 0.02);
    const isDefaultPuck = matched?.id === "P";
    scheduleUrlSync(
      {
        view: viewMode === "flat" ? null : viewMode,
        stiff: Math.abs(c2 - 3.4) < 1e-3 ? null : c2.toFixed(2),
        bud: Math.abs(budget - 3.2) < 1e-3 ? null : budget.toFixed(2),
        scm: useScm ? null : "0",
        preset: matched && !isDefaultPuck ? matched.id : null,
        pu: matched ? null : goalU.toFixed(2),
        pv: matched ? null : goalV.toFixed(2)
      },
      immediate
    );
  };

  let rafId = null;
  let lastTime = performance.now();

  const drawScene = () => {
    viewBtns.forEach((b) => b.setAttribute("aria-pressed", b.dataset.sheetView === viewMode ? "true" : "false"));

    // 1. Deformed mesh lines
    for (let j = 0; j < NV; j++) {
      const rowPts = [];
      for (let i = 0; i < NU; i++) rowPts.push([uGrid[i], vGrid[j]]);
      hLines[j].setAttribute("d", polyPath(rowPts));
    }
    for (let i = 0; i < NU; i++) {
      const colPts = [];
      for (let j = 0; j < NV; j++) colPts.push([uGrid[i], vGrid[j]]);
      vLines[i].setAttribute("d", polyPath(colPts));
    }

    // 2. Causal Y' boundary (smoothly rotates vertical when mediator propagation scmAlpha -> 0)
    const { aU, aV } = causalWeights(scmAlpha);
    const uCut = needCausalDrop / aU;
    const bCurve = [];
    if (aV > 0.012) {
      const vCut = needCausalDrop / aV;
      if (vCut <= vMax + 0.8) {
        bCurve.push([uMin, vCut]);
        for (let s = 0; s <= 24; s++) {
          const u = (s / 24) * uCut;
          bCurve.push([u, vCut * (1 - s / 24)]);
        }
      } else {
        const uAtTop = Math.max(0, (needCausalDrop - aV * vMax) / aU);
        bCurve.push([uAtTop, vMax]);
        for (let s = 1; s <= 24; s++) {
          const u = uAtTop + (s / 24) * (uCut - uAtTop);
          const v = Math.max(0, (needCausalDrop - aU * u) / aV);
          bCurve.push([u, v]);
        }
      }
    } else {
      bCurve.push([uCut, vMax], [uCut, 0]);
    }
    bCurve.push([uCut, vMin]);
    causalBoundaryPath.setAttribute("d", polyPath(bCurve));

    const safePoly = [...bCurve, [uMax, vMin], [uMax, vMax]];
    if (bCurve[0][0] > uMin + 0.01) {
      safePoly.push([bCurve[0][0], vMax]);
    } else {
      safePoly.push([uMin, vMax]);
    }
    safeZonePath.setAttribute("d", polyPath(safePoly, true));
    const safeLblPos = sheetPoint(Math.max(1.95, uCut + 0.36), 0.92);
    safeLabel.setAttribute("x", Math.min(615, safeLblPos.x).toFixed(1));
    safeLabel.setAttribute("y", Math.max(44, safeLblPos.y).toFixed(1));

    // 3. Observational shortcut zone in v < 0
    const vMirageZero = -needCausalDrop / 0.25;
    const miragePoly = [[uMin, vMirageZero], [0, vMirageZero]];
    for (let s = 1; s <= 16; s++) {
      const u = (s / 16) * uCut;
      const vReq = -(needCausalDrop - aU * u) / 0.25;
      miragePoly.push([u, vReq]);
    }
    miragePoly.push([uCut, -0.02], [uCut, vMin], [uMin, vMin]);
    mirageZonePath.setAttribute("d", polyPath(miragePoly, true));
    mirageZonePath.setAttribute("opacity", (0.85 - 0.57 * warpAlpha).toFixed(2));
    const mLbl = sheetPoint(1.18, -0.86);
    mirageLabel.setAttribute("x", Math.min(525, mLbl.x).toFixed(1));
    mirageLabel.setAttribute("y", Math.min(400, mLbl.y).toFixed(1));
    mirageLabel.setAttribute("opacity", (0.95 - 0.42 * warpAlpha).toFixed(2));

    // 4. Untruncated shift-effort budget frontier (valid causal quadrant u >= 0, v >= 0)
    const rMax = Math.sqrt(Math.max(0.05, dispBudget - kappa));
    const budPts = [[0, 0]];
    for (let i = 0; i <= 64; i++) {
      const th = (i / 64) * (Math.PI / 2);
      const zu = rMax * Math.cos(th);
      const zv = rMax * Math.sin(th);
      const u = Math.pow((zu * zu) / c1, 1.0 / gamma1);
      const v = Math.pow((zv * zv) / dispC2, 1.0 / gamma2);
      budPts.push([u, v]);
    }
    budgetFillPath.setAttribute("d", polyPath(budPts, true));

    const uBudAxis = Math.pow((rMax * rMax) / c1, 1.0 / gamma1);
    const budTagPt = sheetPoint(uBudAxis, 0);
    budgetRingLabel.setAttribute("x", Math.min(768, Math.max(444, budTagPt.x - 8)).toFixed(1));
    budgetRingLabel.setAttribute("y", Math.min(400, budTagPt.y + 18).toFixed(1));
    budgetRingLabel.setAttribute("text-anchor", "end");
    budgetRingLabel.textContent =
      viewMode === "warped"
        ? `Equal-effort isochrone (B = ${budget.toFixed(2)})`
        : `Monthly effort limit (B = ${budget.toFixed(2)})`;

    // 5. DiCE 1.00-unit ruler circle
    const dicePts = [];
    for (let deg = -105; deg <= 110; deg += 3) {
      const rad = (deg * Math.PI) / 180;
      dicePts.push([Math.cos(rad), Math.sin(rad)]);
    }
    diceCirclePath.setAttribute("d", polyPath(dicePts));
    const rulerTagPt = sheetPoint(Math.cos(-0.62), Math.sin(-0.62));
    rulerRingLabel.setAttribute("x", Math.min(620, rulerTagPt.x + 10).toFixed(1));
    rulerRingLabel.setAttribute("y", rulerTagPt.y.toFixed(1));

    // 6. Candidate rays & targets
    const originPt = sheetPoint(0, 0);
    for (const c of candidateEls) {
      const tp = sheetPoint(c.u, c.v);
      const dx = tp.x - originPt.x;
      const dy = tp.y - originPt.y;
      const dist = Math.hypot(dx, dy) || 1;
      const endX = tp.x - (dx / dist) * 8;
      const endY = tp.y - (dy / dist) * 8;
      c.ray.setAttribute("x1", originPt.x.toFixed(1));
      c.ray.setAttribute("y1", originPt.y.toFixed(1));
      c.ray.setAttribute("x2", endX.toFixed(1));
      c.ray.setAttribute("y2", endY.toFixed(1));
      c.dot.setAttribute("cx", tp.x.toFixed(1));
      c.dot.setAttribute("cy", tp.y.toFixed(1));
      const lx = Math.max(66, Math.min(782, tp.x + c.labelDx));
      const ly = Math.max(36, Math.min(398, tp.y + c.labelDy));
      c.txt.setAttribute("x", lx.toFixed(1));
      c.txt.setAttribute("y", ly.toFixed(1));
    }

    // 7. Origin, spring coil, and draggable puck
    originDot.setAttribute("cx", originPt.x.toFixed(1));
    originDot.setAttribute("cy", originPt.y.toFixed(1));
    originLabel.setAttribute("x", (originPt.x - 12).toFixed(1));
    originLabel.setAttribute("y", (originPt.y - 10).toFixed(1));

    const puckPt = sheetPoint(puckU, puckV);
    puckGroup.setAttribute("transform", `translate(${puckPt.x.toFixed(1)}, ${puckPt.y.toFixed(1)})`);
    springCoilPath.setAttribute("d", buildSpringPath(originPt.x, originPt.y, puckPt.x, puckPt.y));

    if (isDragging && pointerRawScreen) {
      pointerGuideLine.setAttribute("x1", puckPt.x.toFixed(1));
      pointerGuideLine.setAttribute("y1", puckPt.y.toFixed(1));
      pointerGuideLine.setAttribute("x2", pointerRawScreen.x.toFixed(1));
      pointerGuideLine.setAttribute("y2", pointerRawScreen.y.toFixed(1));
      pointerGuideLine.setAttribute("opacity", "0.75");
    } else {
      pointerGuideLine.setAttribute("opacity", "0");
    }

    // 8. Live metrics readout
    const st = evaluateState(puckU, puckV, c2, budget, scmAlpha);
    const over = !st.withinBudget || st.isMirage;
    const coilColor = st.isMirage || !st.withinBudget ? "#a83a10" : st.clearsCausal ? "#1f7a46" : "#075d65";
    springCoilPath.setAttribute("stroke", coilColor);
    puckCore.setAttribute("fill", coilColor);

    elRuler.textContent = `${st.ruler.toFixed(2)} map units`;
    elEffort.textContent = st.usesNonCausal
      ? `${st.effort.toFixed(2)} file edit (excluded)`
      : `${st.effort.toFixed(2)} / ${budget.toFixed(2)} budget`;
    const pct = st.usesNonCausal ? 100 : Math.min(100, (st.effort / budget) * 100);
    elBar.style.inlineSize = `${pct.toFixed(1)}%`;
    elBar.classList.toggle("is-over", !st.withinBudget);

    elDrop.textContent = st.causalDrop > 0.005 ? `\u2212${(st.causalDrop * 100).toFixed(1)} pp` : "0.0 pp";
    elDrop.classList.toggle("is-safe", st.clearsCausal && !st.isMirage && !st.usesNonCausal);
    elDrop.classList.toggle("is-trap", st.isMirage || st.usesNonCausal);

    elVerdict.textContent = st.verdict;
    elVerdict.classList.toggle("is-safe", st.clearsCausal && st.withinBudget && !st.isMirage);
    elVerdict.classList.toggle("is-trap", over && st.ruler >= 0.05);
  };

  const stepPhysics = (now) => {
    const dt = Math.min(0.032, Math.max(0.004, (now - lastTime) / 1000));
    lastTime = now;
    const instant = reducedMotionQuery.matches;
    const goalWarp = viewMode === "warped" ? 1.0 : 0.0;
    const goalScm = useScm ? 1.0 : 0.0;

    if (instant) {
      warpAlpha = goalWarp;
      warpVel = 0;
      dispC2 = c2;
      dispC2Vel = 0;
      dispBudget = budget;
      dispBudgetVel = 0;
      scmAlpha = goalScm;
      scmVel = 0;
      if (!isDragging) {
        puckU = goalU;
        puckV = goalV;
        puckVU = 0;
        puckVV = 0;
      }
      drawScene();
      rafId = null;
      return;
    }

    const kSheet = 155;
    const dSheet = 18;
    warpVel += (kSheet * (goalWarp - warpAlpha) - dSheet * warpVel) * dt;
    warpAlpha += warpVel * dt;

    dispC2Vel += (kSheet * (c2 - dispC2) - dSheet * dispC2Vel) * dt;
    dispC2 += dispC2Vel * dt;

    dispBudgetVel += (kSheet * (budget - dispBudget) - dSheet * dispBudgetVel) * dt;
    dispBudget += dispBudgetVel * dt;

    scmVel += (kSheet * (goalScm - scmAlpha) - dSheet * scmVel) * dt;
    scmAlpha = Math.max(0, Math.min(1.05, scmAlpha + scmVel * dt));

    if (!isDragging) {
      const kPuck = 180;
      const dPuck = 20;
      puckVU += (kPuck * (goalU - puckU) - dPuck * puckVU) * dt;
      puckVV += (kPuck * (goalV - puckV) - dPuck * puckVV) * dt;
      puckU += puckVU * dt;
      puckV += puckVV * dt;
    }

    drawScene();

    const residual =
      Math.abs(goalWarp - warpAlpha) +
      Math.abs(warpVel) * 0.05 +
      Math.abs(c2 - dispC2) +
      Math.abs(budget - dispBudget) +
      Math.abs(goalScm - scmAlpha) +
      Math.hypot(goalU - puckU, goalV - puckV) +
      Math.hypot(puckVU, puckVV) * 0.05;

    if (isDragging || residual > 0.002) {
      rafId = requestAnimationFrame(stepPhysics);
    } else {
      warpAlpha = goalWarp;
      dispC2 = c2;
      dispBudget = budget;
      scmAlpha = goalScm;
      if (!isDragging) {
        puckU = goalU;
        puckV = goalV;
      }
      drawScene();
      rafId = null;
    }
  };

  const wakePhysics = () => {
    if (reducedMotionQuery.matches) {
      lastTime = performance.now();
      stepPhysics(lastTime);
      return;
    }
    if (!rafId) {
      lastTime = performance.now();
      rafId = requestAnimationFrame(stepPhysics);
    }
  };

  const announceState = (prefix = "") => {
    if (!srLive) return;
    const st = evaluateState(goalU, goalV, c2, budget, useScm ? 1.0 : 0.0);
    srLive.textContent = `${prefix ? `${prefix}: ` : ""}${st.verdict}, effort ${st.effort.toFixed(2)} of ${budget.toFixed(2)} budget, causal risk change ${(st.causalDrop * 100).toFixed(1)} percentage points.`;
  };

  let cycleIdx = 0;

  const setActivePreset = (id) => {
    presetBtns.forEach((b) => b.setAttribute("aria-pressed", b.dataset.puckPreset === id ? "true" : "false"));
  };

  const moveToPreset = (id, announce = false) => {
    const idx = CANDIDATES.findIndex((c) => c.id === id);
    if (idx < 0) return;
    cycleIdx = idx;
    const found = CANDIDATES[idx];
    goalU = found.u;
    goalV = found.v;
    setActivePreset(id);
    syncSheetUrl();
    wakePhysics();
    if (announce) announceState(found.title);
  };

  const clientToSvg = (clientX, clientY) => {
    const rect = svg.getBoundingClientRect();
    return {
      x: ((clientX - rect.left) / Math.max(1, rect.width)) * 820,
      y: ((clientY - rect.top) / Math.max(1, rect.height)) * 436
    };
  };

  const screenToCompliantUV = (sx, sy) => {
    if (viewMode === "flat") {
      const rawU = (sx - 236) / 130;
      const rawV = (236 - sy) / 130;
      const compU = rawU >= 0 ? rawU / (1 + 0.05 * rawU) : rawU * 0.7;
      const compV =
        rawV >= 0
          ? rawV / (1 + 0.16 * Math.max(0, c2 - 1.0) * Math.pow(Math.max(0, rawV), 0.4))
          : rawV;
      return {
        u: Math.max(-0.35, Math.min(2.70, compU)),
        v: Math.max(-1.08, Math.min(1.22, compV))
      };
    }
    const zu = (sx - 236) / 114;
    const rawDy = 292 - sy;
    const u = Math.sign(zu) * Math.pow((zu * zu) / c1, 1.0 / gamma1);
    let v = 0;
    if (rawDy >= 0) {
      const zv = rawDy / 114;
      v = Math.pow((zv * zv) / c2, 1.0 / gamma2);
    } else {
      v = Math.min(0, rawDy / 90);
    }
    return {
      u: Math.max(-0.35, Math.min(2.70, u)),
      v: Math.max(-1.08, Math.min(1.22, v))
    };
  };

  const invertCompliantScreen = (targetU, targetV) => {
    let loX = -200, hiX = 1100;
    for (let it = 0; it < 26; it++) {
      const mid = 0.5 * (loX + hiX);
      if (screenToCompliantUV(mid, 236).u < targetU) loX = mid;
      else hiX = mid;
    }
    let loY = -200, hiY = 650;
    for (let it = 0; it < 26; it++) {
      const mid = 0.5 * (loY + hiY);
      if (screenToCompliantUV(236, mid).v > targetV) loY = mid;
      else hiY = mid;
    }
    return { x: 0.5 * (loX + hiX), y: 0.5 * (loY + hiY) };
  };

  let grabOffsetX = 0;
  let grabOffsetY = 0;

  puckGroup.addEventListener("pointerdown", (ev) => {
    if (ev.button !== 0) return;
    ev.preventDefault();
    puckVU = 0;
    puckVV = 0;
    goalU = puckU;
    goalV = puckV;
    const invScreen = invertCompliantScreen(puckU, puckV);
    const ptr = clientToSvg(ev.clientX, ev.clientY);
    grabOffsetX = ptr.x - invScreen.x;
    grabOffsetY = ptr.y - invScreen.y;
    isDragging = true;
    puckGroup.classList.add("dragging");
    puckGroup.setPointerCapture(ev.pointerId);
    setActivePreset(null);
    wakePhysics();
  });

  puckGroup.addEventListener("pointermove", (ev) => {
    if (!puckGroup.hasPointerCapture(ev.pointerId)) return;
    const ptr = clientToSvg(ev.clientX, ev.clientY);
    const adjX = ptr.x - grabOffsetX;
    const adjY = ptr.y - grabOffsetY;
    pointerRawScreen = { x: ptr.x, y: ptr.y };
    const next = screenToCompliantUV(adjX, adjY);
    puckU = next.u;
    puckV = next.v;
    goalU = next.u;
    goalV = next.v;
    wakePhysics();
  });

  puckGroup.addEventListener("lostpointercapture", () => {
    if (!isDragging) return;
    isDragging = false;
    pointerRawScreen = null;
    puckGroup.classList.remove("dragging");
    for (let idx = 0; idx < CANDIDATES.length; idx++) {
      const c = CANDIDATES[idx];
      if (Math.hypot(puckU - c.u, puckV - c.v) < 0.11) {
        goalU = c.u;
        goalV = c.v;
        cycleIdx = idx;
        setActivePreset(c.id);
        break;
      }
    }
    syncSheetUrl();
    wakePhysics();
    announceState("Puck released");
  });

  puckGroup.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" || ev.key === " ") {
      ev.preventDefault();
      cycleIdx = (cycleIdx + 1) % (CANDIDATES.length + 1);
      if (cycleIdx < CANDIDATES.length) {
        moveToPreset(CANDIDATES[cycleIdx].id, true);
      } else {
        goalU = 0;
        goalV = 0;
        setActivePreset(null);
        syncSheetUrl();
        wakePhysics();
        announceState("Reset puck to baseline File 04 x");
      }
      return;
    }
    const step = 0.08;
    let moved = false;
    if (ev.key === "ArrowRight") { goalU = Math.min(2.70, goalU + step); moved = true; }
    else if (ev.key === "ArrowLeft") { goalU = Math.max(-0.35, goalU - step); moved = true; }
    else if (ev.key === "ArrowUp") { goalV = Math.min(1.22, goalV + step); moved = true; }
    else if (ev.key === "ArrowDown") { goalV = Math.max(-1.08, goalV - step); moved = true; }
    if (moved) {
      ev.preventDefault();
      setActivePreset(null);
      syncSheetUrl();
      wakePhysics();
      announceState("Moved puck");
    }
  });

  viewBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      viewMode = btn.dataset.sheetView;
      syncSheetUrl();
      wakePhysics();
      announceState(viewMode === "warped" ? "Stretched to equal-effort isochrone" : "Feature-space ruler map");
    });
  });

  stiffSlider.addEventListener("input", () => {
    c2 = Number(stiffSlider.value);
    syncSheetUrl();
    wakePhysics();
  });

  budgetSlider.addEventListener("input", () => {
    budget = Number(budgetSlider.value);
    syncSheetUrl();
    wakePhysics();
  });

  if (scmCheck) {
    scmCheck.addEventListener("change", () => {
      useScm = scmCheck.checked;
      syncSheetUrl();
      wakePhysics();
      announceState(useScm ? "Mediator propagation enabled" : "Mediator held fixed");
    });
  }

  presetBtns.forEach((btn) => {
    btn.addEventListener("click", () => moveToPreset(btn.dataset.puckPreset, true));
  });

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      goalU = 0;
      goalV = 0;
      cycleIdx = CANDIDATES.length;
      setActivePreset(null);
      syncSheetUrl();
      wakePhysics();
      announceState("Reset puck to baseline stay x");
    });
  }

  let copyTimer = null;
  if (copyBtn) {
    copyBtn.addEventListener("click", async () => {
      if (copyTimer) clearTimeout(copyTimer);
      syncSheetUrl(true);
      try {
        await navigator.clipboard.writeText(window.location.href);
        copyBtn.textContent = "Copied link \u2713";
      } catch {
        copyBtn.textContent = "Use address bar URL";
      }
      copyTimer = setTimeout(() => {
        copyBtn.innerHTML = 'Copy view <span aria-hidden="true">↗</span>';
      }, 1800);
    });
  }

  setActivePreset(initialPreset);
  drawScene();
}

// Part 04: King & Zeng Model-Agreement & Historical-Overlap Chart
function initModelDependenceLab(data) {
  const rays = data.model_dependence_rays;
  const slLambda = document.getElementById("sl-lambda");
  const svg = document.getElementById("svg-md");
  if (!rays || !slLambda || !svg) return;

  const buttons = Array.from(document.querySelectorAll("button[data-md-ray]"));
  const slSwatch = document.getElementById("sl-swatch");
  const tau = Number(data.meta?.threshold_tau || 0.3562);
  const ESS_FLOOR = Number(data.meta?.min_overlap_ess ?? 15);

  const rawRay = urlState.get("ray");
  let which = VALID_RAYS.has(rawRay) ? rawRay : "capre";
  if (urlState.has("lam")) {
    const num = Number(urlState.get("lam"));
    if (Number.isFinite(num)) slLambda.value = String(Math.min(1.5, Math.max(0.0, num)));
  }

  wireSlider(slLambda, document.getElementById("val-lambda"), (v) => v.toFixed(2), "disagreement caution");

  const render = (syncUrl = false) => {
    buttons.forEach((b) => b.setAttribute("aria-pressed", b.dataset.mdRay === which ? "true" : "false"));
    const lam = Number(slLambda.value);
    if (syncUrl) {
      scheduleUrlSync({
        ray: which === "capre" ? null : which,
        lam: Math.abs(lam - 0.5) < 1e-3 ? null : lam.toFixed(2)
      });
    }

    const ray = which === "capre" ? rays.capre_manifold_ray : rays.proxy_shortcut_ray;
    const steps = rays.steps;
    const W = 680, H = 308;
    const padL = 58, padR = 34, padT = 30, padB = 46;
    const pw = W - padL - padR;
    const ph = H - padT - padB;
    const yMax = 0.94;
    const xAt = (i) => padL + (i / (steps.length - 1)) * pw;
    const yAt = (p) => padT + ph - (Math.min(yMax, Math.max(0, p)) / yMax) * ph;

    const stackColor = which === "capre" ? "#075d65" : "#a83a10";
    if (slSwatch) slSwatch.style.background = stackColor;

    svg.innerHTML = "";

    for (const yv of [0.0, 0.2, 0.4, 0.6, 0.8]) {
      const yy = yAt(yv);
      svg.appendChild(svgEl("line", { x1: padL, y1: yy, x2: W - padR, y2: yy, stroke: "#eceee9" }));
      svg.appendChild(svgEl("text", { x: padL - 8, y: yy + 3, "text-anchor": "end", "font-size": "10", fill: "#656c68" }, `${Math.round(yv * 100)}%`));
    }

    const tickIndices = [];
    for (let i = 0; i < steps.length; i += 2) tickIndices.push(i);
    if (tickIndices[tickIndices.length - 1] !== steps.length - 1) tickIndices.push(steps.length - 1);
    for (const i of tickIndices) {
      const xx = xAt(i);
      svg.appendChild(svgEl("line", { x1: xx, y1: padT + ph, x2: xx, y2: padT + ph + 4, stroke: "#656c68" }));
      const tickLbl = i === 0 ? "0% (observed)" : i === steps.length - 1 ? "100% (proposed)" : `${Math.round(steps[i] * 100)}%`;
      const tickAnchor = i === steps.length - 1 ? "end" : i === 0 ? "start" : "middle";
      svg.appendChild(svgEl("text", { x: xx, y: padT + ph + 16, "text-anchor": tickAnchor, "font-size": "10", fill: "#656c68" }, tickLbl));
    }

    // Always draw ±1 sigma_MD inter-model spread band so divergence is visible even at lambda = 0
    let bandUpper = "";
    let bandLower = "";
    steps.forEach((_, i) => {
      const u = ray.mean_risk[i] + ray.sigma_md[i];
      const l = Math.max(0, ray.mean_risk[i] - ray.sigma_md[i]);
      bandUpper += `${i === 0 ? "M" : " L"} ${xAt(i).toFixed(1)} ${yAt(u).toFixed(1)}`;
      bandLower = ` L ${xAt(i).toFixed(1)} ${yAt(l).toFixed(1)}` + bandLower;
    });
    svg.appendChild(
      svgEl("path", {
        d: `${bandUpper}${bandLower} Z`,
        fill: which === "capre" ? "rgba(8, 126, 139, 0.14)" : "rgba(168, 58, 16, 0.14)"
      })
    );

    svg.appendChild(svgEl("line", { x1: padL, y1: yAt(tau), x2: W - padR, y2: yAt(tau), stroke: "#242a29", "stroke-width": "1.2", "stroke-dasharray": "5,4" }));
    svg.appendChild(
      svgEl(
        "text",
        {
          x: padL + 8,
          y: yAt(tau) - 7,
          "text-anchor": "start",
          "font-size": "10.5",
          fill: "#242a29",
          "paint-order": "stroke",
          stroke: "rgba(255, 255, 255, 0.92)",
          "stroke-width": "3.5",
          "stroke-linejoin": "round"
        },
        `Underwriting cutoff (${(tau * 100).toFixed(1)}% risk)`
      )
    );

    const styleByLearner = {
      elastic_glm: { color: "#17365d", dash: "none" },
      additive_gam: { color: "#087e8b", dash: "7,4" },
      hist_gbdt: { color: "#8a6d3b", dash: "2,3" },
      regularized_rf: { color: "#6b4c7a", dash: "8,3,2,3" }
    };
    for (const [name, vals] of Object.entries(ray.per_learner)) {
      let d = "";
      vals.forEach((v, i) => {
        d += `${i === 0 ? "M" : " L"} ${xAt(i).toFixed(1)} ${yAt(v).toFixed(1)}`;
      });
      const st = styleByLearner[name] || { color: "#656c68", dash: "none" };
      svg.appendChild(svgEl("path", { d, fill: "none", stroke: st.color, "stroke-width": "1.45", "stroke-dasharray": st.dash, opacity: "0.84" }));
    }

    // SuperLearner ensemble curve
    let slD = "";
    ray.mean_risk.forEach((v, i) => {
      slD += `${i === 0 ? "M" : " L"} ${xAt(i).toFixed(1)} ${yAt(v).toFixed(1)}`;
    });
    svg.appendChild(svgEl("path", { d: slD, fill: "none", stroke: stackColor, "stroke-width": "2.7" }));

    // Moving caution-adjusted upper risk bound (p_SL + lambda_MD * sigma_MD)
    if (lam > 0.001) {
      let cautD = "";
      steps.forEach((_, i) => {
        const u = ray.mean_risk[i] + lam * ray.sigma_md[i];
        cautD += `${i === 0 ? "M" : " L"} ${xAt(i).toFixed(1)} ${yAt(u).toFixed(1)}`;
      });
      svg.appendChild(
        svgEl("path", {
          d: cautD,
          fill: "none",
          stroke: stackColor,
          "stroke-width": "1.9",
          "stroke-dasharray": "4,3"
        })
      );
    }

    const last = steps.length - 1;
    const meanEnd = ray.mean_risk[last];
    const sdEnd = ray.sigma_md[last];
    const essEnd = ray.ess[last];
    const upperEnd = meanEnd + lam * sdEnd;
    const learnerEntries = Object.values(ray.per_learner);
    const nLearners = learnerEntries.length;
    const learnerEnds = learnerEntries.map((arr) => arr[last]);
    const minL = Math.min(...learnerEnds);
    const maxL = Math.max(...learnerEnds);
    const spreadPP = (maxL - minL) * 100;
    const meetsEss = essEnd >= ESS_FLOOR;
    const clearsUpper = upperEnd <= tau;

    // Direct visual callout badge on the chart
    const essFormatted = essEnd >= 10 ? essEnd.toFixed(0) : essEnd.toFixed(1);
    const badgeText = `${essFormatted} comparable files · ${nLearners} models span ${spreadPP.toFixed(spreadPP < 5 ? 1 : 0)} pp`;
    svg.appendChild(
      svgEl(
        "text",
        {
          x: W - padR - 4,
          y: 20,
          "text-anchor": "end",
          "font-family": "DM Sans, sans-serif",
          "font-size": "11.5",
          "font-weight": "600",
          fill: clearsUpper ? "#075d65" : "#a83a10"
        },
        badgeText
      )
    );

    svg.appendChild(svgEl("line", { x1: padL, y1: padT + ph, x2: W - padR, y2: padT + ph, stroke: "#242a29", "stroke-width": "1.2" }));
    svg.appendChild(svgEl("line", { x1: padL, y1: padT, x2: padL, y2: padT + ph, stroke: "#242a29", "stroke-width": "1.2" }));
    svg.appendChild(svgEl("text", { x: padL + pw / 2, y: H - 6, "text-anchor": "middle", "font-size": "11.5", fill: "#656c68" }, "Step along proposed change (from File 04 observed profile at left to full proposal at right)"));
    svg.appendChild(svgEl("text", { x: 16, y: padT + ph / 2, "text-anchor": "middle", "font-size": "11.5", fill: "#656c68", transform: `rotate(-90 16 ${padT + ph / 2})` }, "Predicted 12m default risk"));

    const where = which === "capre" ? "Along the supported repayment plan" : "Along the full-file alert and inquiry shortcut";
    const obsEl = document.getElementById("md-observation");
    if (!obsEl) return;

    if (which === "capre") {
      const clearIdx = ray.mean_risk.findIndex((mVal, i) => mVal + lam * ray.sigma_md[i] <= tau);
      const clearNote =
        clearIdx >= 0
          ? `clearing the ${(tau * 100).toFixed(1)}% cutoff by the ${Math.round(steps[clearIdx] * 100)}% step (${ray.ess[clearIdx].toFixed(1)} comparable files)`
          : `approaching the ${(tau * 100).toFixed(1)}% cutoff`;
      obsEl.textContent = `${where}, the ${nLearners} learners stay tightly aligned (${(minL * 100).toFixed(1)}% to ${(maxL * 100).toFixed(1)}% at 100%, ensemble ${(meanEnd * 100).toFixed(1)}%, caution bound ${(upperEnd * 100).toFixed(1)}%), ${clearNote} before local density tapers to ${essFormatted} files at the outer end.`;
    } else if (!clearsUpper) {
      obsEl.textContent = `${where}, the ${nLearners} learners fan apart across ${spreadPP.toFixed(0)} percentage points (${(minL * 100).toFixed(1)}% on boosted trees vs. ${(maxL * 100).toFixed(1)}% on logistic regression, with ${essFormatted} kernel-weighted files); the caution-adjusted bound (${(upperEnd * 100).toFixed(1)}%) stays above the ${(tau * 100).toFixed(1)}% cutoff.`;
    } else {
      obsEl.textContent = `${where}, the ${nLearners} learners still span ${spreadPP.toFixed(0)} percentage points (${(minL * 100).toFixed(1)}% to ${(maxL * 100).toFixed(1)}%, with ${essFormatted} kernel-weighted files); only at low caution (${lam.toFixed(2)}) does the upper bound (${(upperEnd * 100).toFixed(1)}%) dip below the ${(tau * 100).toFixed(1)}% cutoff.`;
    }
  };

  buttons.forEach((b) => {
    b.addEventListener("click", () => {
      which = b.dataset.mdRay;
      render(true);
    });
  });
  slLambda.addEventListener("input", () => render(true));
  render(false);
}

// Section #class-kit Disclosure: Accessible Code Tabs
function initCodeTabs() {
  const tablist = document.querySelector(".code-tablist");
  if (!tablist) return;
  const tabs = Array.from(tablist.querySelectorAll('button[type="button"]'));
  const panels = tabs.map((t) => document.querySelector(`[aria-labelledby="${t.id}"]`));

  const selectTab = (selected, moveFocus = false) => {
    tabs.forEach((tab, idx) => {
      const active = tab === selected;
      tab.setAttribute("aria-selected", active ? "true" : "false");
      tab.toggleAttribute("focusgroupstart", active);
      if (!HAS_NATIVE_FOCUSGROUP) {
        tab.setAttribute("tabindex", active ? "0" : "-1");
      }
      const panel = panels[idx];
      if (panel) {
        if (active) {
          panel.removeAttribute("hidden");
          panel.setAttribute("tabindex", "0");
        } else {
          panel.setAttribute("hidden", "until-found");
          panel.removeAttribute("tabindex");
        }
      }
    });
    if (moveFocus) selected.focus();
    try {
      selected.scrollIntoView({ block: "nearest", inline: "nearest", container: "nearest" });
    } catch {
      selected.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    }
  };

  if (!HAS_NATIVE_FOCUSGROUP) {
    tabs.forEach((t, i) => t.setAttribute("tabindex", i === 0 ? "0" : "-1"));
  }

  tabs.forEach((tab, idx) => {
    tab.addEventListener("click", () => selectTab(tab, false));
    tab.addEventListener("focus", () => selectTab(tab, false));
    if (!HAS_NATIVE_FOCUSGROUP) {
      tab.addEventListener("keydown", (ev) => {
        if (ev.key === "ArrowRight" || ev.key === "ArrowLeft") {
          ev.preventDefault();
          const nextIdx = (idx + (ev.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length;
          selectTab(tabs[nextIdx], true);
        } else if (ev.key === "Home") {
          ev.preventDefault();
          selectTab(tabs[0], true);
        } else if (ev.key === "End") {
          ev.preventDefault();
          selectTab(tabs[tabs.length - 1], true);
        }
      });
    }
    const panel = panels[idx];
    if (panel) {
      panel.addEventListener("beforematch", () => {
        const parentDetails = panel.closest("details");
        if (parentDetails) parentDetails.open = true;
        selectTab(tab, false);
      });
    }
  });
}

function safeInit(label, fn) {
  try {
    fn();
  } catch (err) {
    console.error(`[CAPRE] ${label} failed:`, err);
  }
}

async function loadCohortData() {
  if (window.location.protocol === "http:" || window.location.protocol === "https:") {
    try {
      const resp = await fetch("./data/worked_cohort.json");
      if (resp.ok) {
        const parsed = await resp.json();
        if (parsed?.ward_patients && parsed?.model_dependence_rays) return parsed;
      }
    } catch {
      // Fall back cleanly to embedded module data
    }
  }
  return FALLBACK_COHORT;
}

async function boot() {
  safeInit("print", initPrintSupport);
  safeInit("dag", initInteractiveDAG);
  safeInit("elasticSheet", initElasticSheet);
  safeInit("codeTabs", initCodeTabs);
  const cohort = await loadCohortData();
  safeInit("wardTable", () => initWardTable(cohort));
  safeInit("modelDependence", () => initModelDependenceLab(cohort));
}

boot();
