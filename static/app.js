let currentState = null;
let scrubberPinnedToLatest = true;

const EVENT_TITLES = {
  DRAIN_TELEMETRY: "Drain sensor reading",
  FEEDER_TRIP_SAFETY: "Street wire cut to 0V (stopped electrocution!)",
  STREETLIGHT_SHED: "Streetlights turned off (+18 kW freed for pumps)",
  KW_TOKEN_AWARD: "Substation awarded 12 kW to pump",
  PUMP_STALL_FAILOVER: "Jammed pump cut; switched to backup pump",
  BLACKOUT_3_MISSED_PINGS: "3 SCADA pings missed -> switched to battery + LoRa",
  NODE_DYING_GASP: "Node dying gasp before power died",
  NEIGHBOR_HEARTBEAT: "Neighbor witness heartbeat paired for RAID",
  VAULT_WITNESS_ACK: "Dry-zone vault witness confirmation",
  PWAVE_MAYDAY_BURST: "Earthquake P-wave Mayday escaped ward!",
  CATACLYSM_DYING_GASP: "Cataclysm Mayday burst escaped to dry vault",
  INRUSH_BROWNOUT_FAULT: "Naive 70% relays caused transformer brownout!",
  BOUNDARY_PHYSICS_FILL: "Reconstructed blind gap using outer water + 11kV gauges",
};

const SOURCE_LABELS = {
  DIRECT_LIVE: "LIVE INTERNET",
  EDGE_WAL_FLASH: "FROM DEVICE FLASH",
  RAID_XOR_SOLVED: "REBUILT VIA RAID MATH",
  PWAVE_MAYDAY_VAULT: "MAYDAY ESCAPE VAULT",
  BUS_MULE_HARVEST: "BMTC BUS MULE",
  NFC_FRAM_PILL: "DRONE ZERO-POWER CHIP",
  BOUNDARY_PHYSICS_INFERRED: "ESTIMATED (PHYSICS)",
};

function setStory(msg) {
  const el = document.getElementById("story-text");
  if (el) el.innerHTML = msg;
}

async function fetchState() {
  try {
    const res = await fetch("/api/state", { cache: "no-store" });
    if (!res.ok) return;
    currentState = await res.json();
    renderAll(currentState);
  } catch (err) {
    console.error("Poll error:", err);
  }
}

async function postAction(url, body = null) {
  const opts = { method: "POST" };
  if (body) {
    opts.headers = { "Content-Type": "application/json" };
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(url, opts);
  if (!res.ok) return;
  currentState = await res.json();
  renderAll(currentState);
}

async function triggerWithStory(url, storyMsg, body = null) {
  setStory(`<strong>What just happened:</strong> ${storyMsg}`);
  await postAction(url, body);
}

async function postRecovery(url) {
  const res = await fetch(url, { method: "POST" });
  if (!res.ok) return;
  const data = await res.json();
  if (data.recovery) {
    if (data.recovery.detail) {
      setStory(`<strong>Recovered:</strong> ${data.recovery.detail}`);
    } else if (data.recovery.wal) {
      setStory(
        `<strong>All Systems Restored:</strong> ${data.recovery.wal.detail} ${data.recovery.raid.detail}`
      );
    }
  }
  if (data.state) {
    currentState = data.state;
    renderAll(currentState);
  }
}

async function toggleAuto() {
  await postAction("/api/sim/toggle_auto");
}

function resetScrubber() {
  scrubberPinnedToLatest = true;
  if (currentState) renderScrubber();
}

async function runGuidedDemo() {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  setStory("<strong>Guided Demo (1/6):</strong> Starting fresh on a normal day in Bellandur Ward...");
  await postAction("/api/sim/reset");
  await postAction("/api/sim/step");
  await wait(1100);

  setStory("<strong>Guided Demo (2/6):</strong> Power &amp; Internet cut! Cloud goes blind, so substations switch to battery UPS and LoRa radio.");
  await postAction("/api/chaos/blackout");
  await wait(1300);

  setStory("<strong>Guided Demo (3/6):</strong> Heavy flood hits 75%! Live street wires cut to 0V to stop electrocution, and streetlights turn off to run pumps.");
  await postAction("/api/chaos/monsoon");
  await postAction("/api/sim/step");
  await wait(1400);

  setStory("<strong>Guided Demo (4/6):</strong> Substation S02 &amp; 6 drains destroyed (0% power)! Notice their local flash is wiped, but RAID math escaped to dry vault V-ORR.");
  await postAction("/api/chaos/kill_subset");
  await wait(1500);

  setStory("<strong>Guided Demo (5/6):</strong> Solving XOR RAID math at dry-zone vault V-ORR — dead S02's missing logs are rebuilt into the Cloud!");
  await postRecovery("/api/recover/raid");
  await wait(1500);

  setStory("<strong>Guided Demo (6/6):</strong> Power &amp; internet restored! Remaining local SQLite flash logs sync with 2-phase ACK — 0 gaps, 100% data reclaimed.");
  await postRecovery("/api/recover/restore_all");
}

function renderAll(state) {
  renderTopBar(state);
  renderKpis(state);
  renderMap(state);
  renderSubstations(state);
  renderPumps(state);
  renderPipeline(state);
  renderScrubber();
}

function renderTopBar(state) {
  const cloudPill = document.getElementById("cloud-pill");
  if (state.cataclysm_active) {
    cloudPill.className = "pill pill-cataclysm";
    cloudPill.textContent = state.earthquake_active
      ? "EARTHQUAKE: WARD & CHIPS DAMAGED"
      : "TOTAL WIPEOUT: ALL NODES DOWN";
  } else if (state.cloud_online) {
    cloudPill.className = "pill pill-online";
    cloudPill.textContent = "INTERNET & CLOUD: ONLINE";
  } else {
    cloudPill.className = "pill pill-offline";
    cloudPill.textContent = "BLACKOUT: CLOUD BLIND (EDGE ACTIVE)";
  }

  document.getElementById("tick-pill").textContent = `STEP #${state.tick}`;
  document.getElementById("ping-pill").textContent =
    state.missed_scada_pings >= 3
      ? "3 MISSED PINGS -> LoRa RADIO"
      : "SCADA LINK: NORMAL";
  const btnNaive = document.getElementById("btn-naive");
  if (btnNaive) {
    btnNaive.textContent = state.naive_relay_mode
      ? "Switch Back to Smart GridPulse (Fix Transformer Overload)"
      : "Compare Old System: Naive 70% Relays (Causes Transformer Brownout)";
    btnNaive.className = state.naive_relay_mode
      ? "btn btn-success btn-center"
      : "btn btn-warn btn-center";
  }
  document.getElementById("rain-badge").textContent =
    `Rain: ${state.rain_mm_hr} mm/hr | Water Inflow: ${state.boundary.upstream_inflow_kl_min} kL/min`;
  document.getElementById("btn-auto").textContent = state.auto_running
    ? "Pause Auto-Sim"
    : "Play Auto-Sim";
}

function renderKpis(state) {
  document.getElementById("kpi-elec").textContent = state.kpis.electrocutions_prevented;
  document.getElementById("kpi-shed").textContent = `${Math.round(state.kpis.kw_shed_saved)} kW`;
  document.getElementById("kpi-stall").textContent = state.kpis.stall_failovers;
  document.getElementById("kpi-pending").textContent = state.pipeline.edge_wal.pending_intact;
  document.getElementById("kpi-raid").textContent = state.kpis.raid_reconstructed;
  document.getElementById("kpi-cloud").textContent = state.pipeline.cloud_scada.total_events;
}

function svgEl(tag, attrs = {}, text = null) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) {
    el.setAttribute(k, String(v));
  }
  if (text !== null) el.textContent = text;
  return el;
}

function renderMap(state) {
  const svg = document.getElementById("ward-map");
  svg.innerHTML = "";

  // Safe Dry-Zone Ridge
  svg.appendChild(
    svgEl("rect", {
      x: 15, y: 12, width: 870, height: 74, rx: 10,
      fill: "rgba(168, 85, 247, 0.08)", stroke: "rgba(168, 85, 247, 0.38)", "stroke-dasharray": "5 4"
    })
  );
  svg.appendChild(
    svgEl("text", { x: 28, y: 31, fill: "#d8b4fe", "font-size": 11.5, "font-weight": 700 },
      "SAFE HIGH GROUND — DRY-ZONE BACKUP TOWERS (NEVER FLOODS)")
  );

  // Outer Ring Road Bus Corridor
  svg.appendChild(
    svgEl("line", { x1: 35, y1: 115, x2: 865, y2: 115, stroke: "#334155", "stroke-width": 8, "stroke-linecap": "round" })
  );
  svg.appendChild(
    svgEl("line", { x1: 35, y1: 115, x2: 865, y2: 115, stroke: "#64748b", "stroke-width": 1.5, "stroke-dasharray": "10 8" })
  );
  svg.appendChild(
    svgEl("text", { x: 38, y: 102, fill: "#cbd5e1", "font-size": 10.5 },
      "OUTER RING ROAD — BMTC BUS CARRIES TRAPPED DATA OUT OF BLACKOUT")
  );

  // Flood Bowl
  svg.appendChild(
    svgEl("rect", {
      x: 30, y: 136, width: 840, height: 348, rx: 14,
      fill: "rgba(14, 116, 144, 0.06)", stroke: "#1e293b"
    })
  );

  const subById = Object.fromEntries(state.substations.map((s) => [s.id, s]));
  const vaultById = Object.fromEntries(state.vaults.map((v) => [v.id, v]));
  const pumpById = Object.fromEntries(state.pumps.map((p) => [p.id, p]));

  // Power / LoRa links
  for (const d of state.drains) {
    const s = subById[d.substation_id];
    const lineColor =
      d.feeder_state === "TRIPPED_FLOOD" ? "#ef4444" : d.status !== "ONLINE" ? "#334155" : "#1e3a5f";
    svg.appendChild(
      svgEl("line", {
        x1: s.x, y1: s.y + 18, x2: d.x, y2: d.y - 14,
        stroke: lineColor,
        "stroke-width": d.feeder_state === "TRIPPED_FLOOD" ? 2.2 : 1.2,
        "stroke-dasharray": d.feeder_state === "TRIPPED_FLOOD" ? "4 3" : "none"
      })
    );
  }

  // Animated LoRa RAID / Mayday beams
  for (const beam of state.lora_beams) {
    const src = subById[beam.from] || state.bus_mule;
    const dst = vaultById[beam.to] || { x: 450, y: 20 };
    if (src && dst) {
      svg.appendChild(
        svgEl("line", {
          x1: src.x, y1: src.y, x2: dst.x, y2: dst.y,
          stroke: beam.kind === "PWAVE_MAYDAY" ? "#f43f5e" : "#a855f7",
          "stroke-width": 2.6, "stroke-dasharray": "6 4"
        })
      );
    }
  }

  // Dry-zone backup vaults
  for (const v of state.vaults) {
    svg.appendChild(
      svgEl("rect", {
        x: v.x - 74, y: v.y - 16, width: 148, height: 32, rx: 8,
        fill: "#2e1065", stroke: "#a855f7", "stroke-width": 1.6
      })
    );
    svg.appendChild(
      svgEl("text", { x: v.x, y: v.y + 4, fill: "#f3e8ff", "font-size": 11, "font-weight": 700, "text-anchor": "middle" },
        `${v.id} Backup Vault`)
    );
  }

  // Substations
  for (const s of state.substations) {
    const dead = s.status === "DEAD" || s.status === "CRUSHED";
    const fill = dead ? "#1e293b" : s.mains_online ? "#0f2942" : "#3b2307";
    const stroke = dead ? "#ef4444" : s.mains_online ? "#22d3ee" : "#f59e0b";
    svg.appendChild(
      svgEl("rect", {
        x: s.x - 54, y: s.y - 20, width: 108, height: 44, rx: 8,
        fill, stroke, "stroke-width": 2.2
      })
    );
    svg.appendChild(
      svgEl("text", { x: s.x, y: s.y - 3, fill: "#f8fafc", "font-size": 11, "font-weight": 800, "text-anchor": "middle" },
        `${s.id} • ${Math.round(s.used_kw)}/${Math.round(s.max_kw)} kW`)
    );
    svg.appendChild(
      svgEl("text", { x: s.x, y: s.y + 13, fill: dead ? "#fca5a5" : "#cbd5e1", "font-size": 9.5, "text-anchor": "middle" },
        dead ? s.status : `Battery ${Math.round(s.battery_pct)}%${s.streetlights_shed ? " • Lights OFF" : ""}`)
    );
  }

  // 24 Drains (clean, readable circles + green pump indicator dot + hover tooltip)
  for (const d of state.drains) {
    const dead = d.status !== "ONLINE";
    let color = "#22d3ee";
    if (dead) color = "#475569";
    else if (d.feeder_state === "TRIPPED_FLOOD" || d.water_level_pct >= 75) color = "#ef4444";
    else if (d.water_level_pct >= 55) color = "#f59e0b";

    const p = d.pump_id ? pumpById[d.pump_id] : null;
    const g = svgEl("g");
    g.appendChild(
      svgEl("title", {}, `${d.id} (${d.substation_id}) | Water: ${d.water_level_pct}% | Wire: ${d.voltage_v}V (${d.feeder_state})${p ? ` | Pump ${p.id}: ${p.state} (${p.amps}A)` : ""}`)
    );

    g.appendChild(
      svgEl("circle", {
        cx: d.x, cy: d.y, r: 19,
        fill: "#0b1220", stroke: color, "stroke-width": d.feeder_state === "TRIPPED_FLOOD" ? 3.2 : 2.2
      })
    );
    g.appendChild(
      svgEl("text", { x: d.x, y: d.y - 1, fill: "#f8fafc", "font-size": 9.5, "font-weight": 700, "text-anchor": "middle" }, d.id)
    );
    g.appendChild(
      svgEl("text", { x: d.x, y: d.y + 11, fill: color, "font-size": 9, "font-weight": 700, "text-anchor": "middle" },
        dead ? "DEAD" : `${Math.round(d.water_level_pct)}%`)
    );

    if (p) {
      const pDotColor =
        p.state === "RUNNING" ? "#10b981" : p.state === "STALLED_OVERCURRENT" ? "#ef4444" : "#64748b";
      g.appendChild(
        svgEl("circle", { cx: d.x + 15, cy: d.y - 14, r: 5, fill: pDotColor, stroke: "#080d18", "stroke-width": 1.4 })
      );
    }
    svg.appendChild(g);
  }

  // Passing BMTC Bus Mule
  const bus = state.bus_mule;
  svg.appendChild(
    svgEl("rect", {
      x: bus.x - 42, y: bus.y - 12, width: 84, height: 24, rx: 6,
      fill: bus.in_dead_zone ? "#78350f" : "#064e3b",
      stroke: bus.in_dead_zone ? "#fbbf24" : "#34d399",
      "stroke-width": 1.8
    })
  );
  svg.appendChild(
    svgEl("text", { x: bus.x, y: bus.y + 4, fill: "#fff", "font-size": 9.5, "font-weight": 700, "text-anchor": "middle" },
      "BMTC BUS")
  );

  // NFC Drone
  const dr = state.drone;
  if (dr.active) {
    svg.appendChild(
      svgEl("circle", { cx: dr.x, cy: dr.y, r: 24, fill: "rgba(34,211,238,0.16)", stroke: "#22d3ee", "stroke-dasharray": "4 3" })
    );
    svg.appendChild(
      svgEl("text", { x: dr.x, y: dr.y + 4, fill: "#67e8f9", "font-size": 10, "font-weight": 800, "text-anchor": "middle" },
        "DRONE")
    );
  }
}

function renderSubstations(state) {
  const container = document.getElementById("sub-cards");
  container.innerHTML = state.substations
    .map((s) => {
      const pct = s.max_kw > 0 ? Math.min(100, Math.round((s.used_kw / s.max_kw) * 100)) : 0;
      const dead = s.status === "DEAD" || s.status === "CRUSHED";
      const barColor = dead ? "#ef4444" : s.mains_online ? "#22d3ee" : "#f59e0b";
      const statusText = dead ? s.status : s.mains_online ? "Mains Power" : "On Battery UPS";
      return `
        <div class="sub-card">
          <div class="sub-head">
            <span>${s.id} (${s.name.split(" ")[0]})</span>
            <span style="color:${barColor}">${statusText}</span>
          </div>
          <div class="bar-bg"><div class="bar-fill" style="width:${pct}%; background:${barColor}"></div></div>
          <div class="mono">Power: ${s.used_kw} / ${s.max_kw} kW • Battery: ${s.battery_pct}%</div>
          <div class="mono">${s.last_action}</div>
        </div>
      `;
    })
    .join("");
}

function renderPumps(state) {
  const drainById = Object.fromEntries(state.drains.map((d) => [d.id, d]));
  const runningCnt = state.pumps.filter((p) => p.state === "RUNNING").length;
  const stalledCnt = state.pumps.filter((p) => p.state === "STALLED_OVERCURRENT").length;
  document.getElementById("pump-summary").textContent =
    `${runningCnt} Running • ${stalledCnt} Jammed • ${state.naive_relay_mode ? "OLD NAIVE MODE (OVERLOAD!)" : "Smart Staggered Mode"}`;

  document.getElementById("pump-tbody").innerHTML = state.pumps
    .map((p) => {
      const d = drainById[p.drain_id] || {};
      const inrush = p.amps > p.rated_amps * 2.0;
      const rowCls =
        p.state === "STALLED_OVERCURRENT"
          ? "row-stalled"
          : inrush
          ? "row-inrush"
          : p.state === "RUNNING"
          ? "row-running"
          : p.state === "DEAD"
          ? "row-dead"
          : "";
      const badge =
        p.state === "RUNNING"
          ? `<span class="badge b-green">${inrush ? "INRUSH SPIKE" : "RUNNING"}</span>`
          : p.state === "STALLED_OVERCURRENT"
          ? `<span class="badge b-red">JAMMED (CUT)</span>`
          : p.state === "DEAD"
          ? `<span class="badge b-gray">DEAD</span>`
          : `<span class="badge b-gray">IDLE</span>`;
      const wire =
        d.voltage_v === 0
          ? `<span class="badge b-red">0V SAFE CUTOFF</span>`
          : `<span class="badge b-gray">${Math.round(d.voltage_v || 230)}V Live</span>`;
      return `
        <tr class="${rowCls}">
          <td><strong>${p.id}</strong> (${p.substation_id})</td>
          <td>${p.drain_id}</td>
          <td>${Math.round(d.water_level_pct || 0)}%</td>
          <td>${wire}</td>
          <td><strong>${p.amps}A</strong> <span class="mono">(rated ${p.rated_amps}A)</span></td>
          <td>${p.runtime_sec} sec</td>
          <td>↪ ${p.bypass_pump_id}</td>
          <td>${badge} <span class="mono">${p.last_reason}</span></td>
        </tr>
      `;
    })
    .join("");
}

function renderPipeline(state) {
  const p = state.pipeline;

  // 1. Local Device Flash
  document.getElementById("edge-stats").innerHTML = `
    <span class="mini-badge">Waiting Upload: <b style="color:#fbbf24">${p.edge_wal.pending_intact}</b></span>
    <span class="mini-badge">Wiped Nodes: <b style="color:#f87171">${p.edge_wal.flash_destroyed}</b></span>
    <span class="mini-badge">FRAM Chips OK: <b style="color:#22d3ee">${p.edge_wal.fram_readable}</b></span>
    <span class="mini-badge">Crushed: <b style="color:#c084fc">${p.edge_wal.fram_crushed}</b></span>
  `;
  document.getElementById("edge-logs").innerHTML = p.edge_wal.recent
    .map((ev) => {
      const cls = !ev.flash_intact ? "destroyed" : ev.sync_state === "PENDING" ? "pending" : "synced";
      const badge = !ev.flash_intact ? "FLASH WIPED" : ev.sync_state === "PENDING" ? "SAVED OFFLINE" : "UPLOADED";
      return `
        <div class="log-item ${cls}">
          <div class="log-top">
            <span>#${ev.seq_id} • ${ev.node_id}</span>
            <span>${badge}</span>
          </div>
          <div class="log-plain">${EVENT_TITLES[ev.event_type] || ev.event_type}</div>
          <div class="mono">Step ${ev.tick} • SHA256:${ev.curr_hash.slice(0, 8)}..</div>
        </div>
      `;
    })
    .join("");

  // 2. Outside Escape Fabric
  document.getElementById("vault-stats").innerHTML = `
    <span class="mini-badge">RAID Math Pairs: <b>${p.escape_fabric.parity_shards_waiting}</b></span>
    <span class="mini-badge">Mayday Alerts: <b>${p.escape_fabric.mayday_digests_waiting}</b></span>
    <span class="mini-badge">On BMTC Bus: <b>${p.escape_fabric.bus_mule_waiting}</b></span>
    <span class="mini-badge">Outer Grid: <b>${state.boundary.upstream_11kv_kw} kW</b></span>
  `;
  document.getElementById("vault-logs").innerHTML =
    p.escape_fabric.recent_shards
      .map(
        (s) => `
      <div class="log-item raid">
        <div class="log-top">
          <span>Backup Pair #${s.shard_id} @ ${s.vault_id}</span>
          <span>${s.recovered ? "REBUILT" : "READY"}</span>
        </div>
        <div class="log-plain">Protects: ${s.pair} (${s.bytes} bytes)</div>
      </div>`
      )
      .join("") || `<div class="mono" style="padding:8px;">Cloud is online — no emergency backup shards needed yet.</div>`;

  // 3. City Cloud Ledger
  const hc = p.cloud_scada.hash_chain;
  let banner = "";
  if (!state.cloud_online) {
    banner = `<div class="blind-banner"><strong>CLOUD BLIND:</strong> Last received #${p.cloud_scada.last_seq}. New events are safely held on devices, dry vaults &amp; BMTC bus!</div>`;
  } else if (hc.valid) {
    banner = `<div class="valid-banner"><strong>100% VERIFIED:</strong> Sequence #${hc.min_seq || 0} → #${hc.max_seq || 0} • 0 missing events!</div>`;
  } else {
    banner = `<div class="blind-banner"><strong>GAP DETECTED:</strong> Missing events between ${JSON.stringify(hc.gaps)}. Click "A. Rebuild via Outside Math" or "E. Restore All"!</div>`;
  }
  document.getElementById("cloud-banner").innerHTML = banner;

  document.getElementById("cloud-logs").innerHTML = p.cloud_scada.recent
    .map((ev) => {
      const cls = ev.recovery_src.includes("RAID") || ev.recovery_src.includes("MAYDAY")
        ? "raid"
        : ev.recovery_src.includes("PHYSICS")
        ? "physics"
        : "synced";
      const srcLabel = SOURCE_LABELS[ev.recovery_src] || ev.recovery_src;
      return `
        <div class="log-item ${cls}">
          <div class="log-top">
            <span>#${ev.seq_id >= 1000000 ? "EST" : ev.seq_id} • ${ev.node_id}</span>
            <span>${srcLabel}</span>
          </div>
          <div class="log-plain">${EVENT_TITLES[ev.event_type] || ev.event_type}</div>
        </div>
      `;
    })
    .join("");
}

function renderScrubber() {
  if (!currentState) return;
  const timeline = currentState.pipeline.cloud_scada.timeline || [];
  const maxTick = Math.max(1, currentState.tick);
  const slider = document.getElementById("tick-scrubber");
  slider.max = String(maxTick);
  if (scrubberPinnedToLatest) slider.value = String(maxTick);
  const chosenTick = Number(slider.value);
  if (chosenTick < maxTick) scrubberPinnedToLatest = false;

  document.getElementById("scrubber-label").textContent = `Showing Step #${chosenTick} of #${maxTick}`;
  const matching = timeline.filter((ev) => ev.tick === chosenTick);
  const container = document.getElementById("scrubber-events");
  if (!matching.length) {
    const isBlind = (currentState.blind_ticks || []).includes(chosenTick);
    container.innerHTML = isBlind
      ? `<div class="blind-banner">Step #${chosenTick}: All ward nodes were dead here — click "D. Fill Silent Gap (Physics)" to reconstruct!</div>`
      : `<div class="mono" style="padding:6px;">No cloud records for Step #${chosenTick} yet (still stored offline or no alert triggered).</div>`;
    return;
  }
  container.innerHTML = matching
    .map(
      (ev) => `
      <div class="log-item synced">
        <div class="log-top">
          <span>#${ev.seq_id >= 1000000 ? "EST" : ev.seq_id} • ${ev.node_id} • ${EVENT_TITLES[ev.event_type] || ev.event_type}</span>
          <span>${SOURCE_LABELS[ev.recovery_src] || ev.recovery_src}</span>
        </div>
        <div class="mono">${ev.payload_json}</div>
      </div>`
    )
    .join("");
}

fetchState();
setInterval(fetchState, 1200);
