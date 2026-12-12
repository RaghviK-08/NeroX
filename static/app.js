(() => {
  const TOKEN_KEY = "nerox_token";
  const CITIZENS_CACHE_KEY = "nerox_registered_citizens";
  let authToken = localStorage.getItem(TOKEN_KEY) || "";
  let currentUser = null;
  let pollTimer = null;
  let lastAdminState = null;
  let inspectedNodeId = null;
  let lastBannerSeen = "";
  const telemetryHistory = [];

  const $ = (id) => document.getElementById(id);
  const esc = (str) =>
    String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  function getCachedCitizens() {
    try {
      return JSON.parse(localStorage.getItem(CITIZENS_CACHE_KEY) || "{}");
    } catch (_) {
      return {};
    }
  }

  function saveCachedCitizen(profile) {
    const all = getCachedCitizens();
    all[profile.username.toLowerCase()] = profile;
    localStorage.setItem(CITIZENS_CACHE_KEY, JSON.stringify(all));
  }

  function showToast(message, tone = "info") {
    const stack = $("toastStack");
    if (!stack) return;
    const el = document.createElement("div");
    el.className = `toast ${tone}`;
    el.textContent = message;
    stack.appendChild(el);
    setTimeout(() => {
      el.remove();
    }, 4200);
  }

  async function api(path, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
    const res = await fetch(path, { ...options, headers });
    if (res.status === 401) {
      logoutLocal();
      throw new Error("Session expired");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Request failed (${res.status})`);
    }
    return data;
  }

  function logoutLocal() {
    authToken = "";
    currentUser = null;
    inspectedNodeId = null;
    localStorage.removeItem(TOKEN_KEY);
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = null;
    $("loginView").classList.remove("hidden");
    $("userView").classList.add("hidden");
    $("adminView").classList.add("hidden");
    $("nodeDrawer").classList.add("hidden");
  }

  async function doLogout() {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch (_) {
      // ignore
    }
    logoutLocal();
  }

  function enterPortal(user) {
    currentUser = user;
    $("loginView").classList.add("hidden");
    if (pollTimer) clearInterval(pollTimer);

    if (user.role === "admin") {
      $("userView").classList.add("hidden");
      $("adminView").classList.remove("hidden");
      $("adminIdentityBadge").textContent = user.display_name || user.username;
      fetchAdminState();
      pollTimer = setInterval(fetchAdminState, 2200);
    } else {
      $("adminView").classList.add("hidden");
      $("userView").classList.remove("hidden");
      $("userIdentityBadge").textContent = user.display_name || user.username;
      fetchUserFeed();
      pollTimer = setInterval(fetchUserFeed, 3000);
    }
  }

  // -------------------------------------------------------------------------
  // Sidebar Tab Navigation (Admin)
  // -------------------------------------------------------------------------
  document.querySelectorAll("#adminNav .nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-tab");
      document.querySelectorAll("#adminNav .nav-item").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      document.querySelectorAll(".tab-pane").forEach((pane) => {
        pane.classList.toggle("active", pane.getAttribute("data-pane") === target);
      });
    });
  });

  $("closeDrawerBtn").addEventListener("click", () => {
    inspectedNodeId = null;
    $("nodeDrawer").classList.add("hidden");
  });

  // -------------------------------------------------------------------------
  // Auth Event Wiring
  // -------------------------------------------------------------------------
  $("tabSignIn").addEventListener("click", () => {
    $("tabSignIn").classList.add("active");
    $("tabRegister").classList.remove("active");
    $("loginForm").classList.remove("hidden");
    $("registerForm").classList.add("hidden");
  });

  $("tabRegister").addEventListener("click", () => {
    $("tabRegister").classList.add("active");
    $("tabSignIn").classList.remove("active");
    $("registerForm").classList.remove("hidden");
    $("loginForm").classList.add("hidden");
  });

  $("fillAdminBtn").addEventListener("click", () => {
    $("tabSignIn").click();
    $("loginUsername").value = "ridhima";
    $("loginPassword").value = "1234";
    $("loginForm").requestSubmit();
  });
  $("fillPritikaBtn").addEventListener("click", () => {
  $("tabSignIn").click();
  $("loginUsername").value = "pritika";
  $("loginPassword").value = "5678";
  $("loginForm").requestSubmit();
});

$("fillRaghviBtn").addEventListener("click", () => {
  $("tabSignIn").click();
  $("loginUsername").value = "raghvi";
  $("loginPassword").value = "9012";
  $("loginForm").requestSubmit();
});

  $("fillUserBtn").addEventListener("click", () => {
    $("tabSignIn").click();
    $("loginUsername").value = "citizen";
    $("loginPassword").value = "floodwatch2026";
    $("loginForm").requestSubmit();
  });

  $("loginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("authError").classList.add("hidden");
    const username = $("loginUsername").value.trim().toLowerCase();
    const password = $("loginPassword").value;

    try {
      const data = await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      authToken = data.token;
      localStorage.setItem(TOKEN_KEY, authToken);
      showToast(`Signed in as ${data.display_name}`);
      enterPortal(data);
    } catch (err) {
      // Auto-restore cached citizen profile if server restarted on free tier
      const cached = getCachedCitizens()[username];
      if (cached && cached.password === password) {
        try {
          await api("/api/auth/register", {
            method: "POST",
            body: JSON.stringify({
              display_name: cached.display_name,
              ward: cached.ward,
              username: cached.username,
              password: cached.password,
            }),
          });
          const retryData = await api("/api/auth/login", {
            method: "POST",
            body: JSON.stringify({ username, password }),
          });
          authToken = retryData.token;
          localStorage.setItem(TOKEN_KEY, authToken);
          showToast(`Welcome back, ${retryData.display_name}`);
          enterPortal(retryData);
          return;
        } catch (_) {
          // fall through to show error
        }
      }
      $("authError").textContent = err.message;
      $("authError").classList.remove("hidden");
    }
  });

  $("registerForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("regError").classList.add("hidden");
    try {
      const display_name = $("regName").value.trim();
      const ward = $("regWard").value;
      const username = $("regUsername").value.trim().toLowerCase();
      const password = $("regPassword").value;

      await api("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({ display_name, ward, username, password }),
      });

      saveCachedCitizen({ display_name, ward, username, password });

      const loginData = await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      authToken = loginData.token;
      localStorage.setItem(TOKEN_KEY, authToken);
      showToast(`Citizen alert account created for ${loginData.display_name}`);
      enterPortal(loginData);
    } catch (err) {
      $("regError").textContent = err.message;
      $("regError").classList.remove("hidden");
    }
  });

  $("userLogoutBtn").addEventListener("click", doLogout);
  $("adminLogoutBtn").addEventListener("click", doLogout);

  // -------------------------------------------------------------------------
  // Citizen / User Portal Rendering
  // -------------------------------------------------------------------------
  async function fetchUserFeed() {
    try {
      const data = await api("/api/user/feed");
      renderUserPortal(data);
    } catch (_) {
      // handled on 401
    }
  }

  function renderUserPortal(data) {
    const riskPill = $("userRiskPill");
    riskPill.textContent = `STATUS: ${data.overall_risk}`;
    riskPill.className = "pill " + (
      data.overall_risk === "NORMAL" ? "pill-normal" :
      data.overall_risk === "ALERT" || data.overall_risk === "RECOVERING" ? "pill-amber" : "pill-crimson"
    );

    $("uRain").textContent = `${data.rain_mm_hr} mm/hr`;
    $("uMaxWater").textContent = `${data.max_water_pct}%`;
    $("uSeismic").textContent = data.seismic_mag > 0
      ? `M${data.seismic_mag} (${data.seismic_pga_g}g)`
      : `${data.seismic_pga_g}g (Calm)`;
    $("uUpdatedAt").textContent = `Updated ${data.updated_at}`;

    const topCritical = (data.threat_alerts || []).find((a) => a.severity === "CRITICAL");
    const banner = $("userCriticalAlertBanner");
    if (topCritical) {
      banner.classList.remove("hidden");
      banner.innerHTML = `<strong>[${esc(topCritical.type)} CRITICAL] ${esc(topCritical.title)}:</strong> ${esc(topCritical.message)} <span class="pill pill-muted">${esc(topCritical.ward)}</span>`;
    } else {
      banner.classList.add("hidden");
    }

    $("uAlertsList").innerHTML = (data.threat_alerts || [])
      .map(
        (a) => `
        <div class="alert-card ${esc(a.severity)}">
          <div class="alert-card-head">
            <strong>${esc(a.title)}</strong>
            <span class="chip ${a.severity === "CRITICAL" ? "chip-danger" : a.severity === "HIGH" ? "chip-warn" : "chip-ok"}">
              ${esc(a.type)} • ${esc(a.severity)}
            </span>
          </div>
          <p>${esc(a.message)}</p>
          <div class="alert-meta">Ward: ${esc(a.ward)} • ${esc(a.timestamp)}</div>
        </div>`
      )
      .join("");

    $("uWardList").innerHTML = (data.ward_advisories || [])
      .map((w) => {
        const cls = w.safety_level === "CRITICAL FLOOD" ? "chip-danger" : w.safety_level === "RISING WATER" ? "chip-warn" : "chip-ok";
        const barColor = w.water_pct >= 75 ? "#f43f5e" : w.water_pct >= 55 ? "#f59e0b" : "#10b981";
        return `
          <div class="ward-card">
            <div class="sub-card-top">
              <span>${esc(w.ward)}</span>
              <span class="chip ${cls}">${esc(w.safety_level)}</span>
            </div>
            <div class="bar-track"><div class="bar-fill" style="width:${w.water_pct}%; background:${barColor};"></div></div>
            <div class="sub-meta">Peak Drain Level: ${w.water_pct}%</div>
          </div>`;
      })
      .join("");

    $("uShelterList").innerHTML = (data.safe_shelters || [])
      .map(
        (s) => `
        <div class="shelter-item">
          <div>
            <strong>${esc(s.name)}</strong>
            <div class="log-sub">Elevation ${esc(s.elevation)}</div>
          </div>
          <span class="chip chip-ok">${esc(s.status)}</span>
        </div>`
      )
      .join("");

    $("uNewsList").innerHTML = (data.flood_news || [])
      .map(
        (n) => `
        <article class="news-card">
          <div class="alert-card-head">
            <span class="chip ${n.tag.includes("EMERGENCY") ? "chip-danger" : n.tag.includes("WARN") ? "chip-warn" : "chip-cyan"}">${esc(n.tag)}</span>
            <span class="log-sub">${esc(n.ward)}</span>
          </div>
          <h4>${esc(n.title)}</h4>
          <p>${esc(n.body)}</p>
          <div class="alert-meta">${esc(n.timestamp)}</div>
        </article>`
      )
      .join("");
  }

  // -------------------------------------------------------------------------
  // Administrator Command Center
  // -------------------------------------------------------------------------
  async function fetchAdminState() {
    try {
      const state = await api("/api/admin/state");
      lastAdminState = state;
      renderAdmin(state);
    } catch (_) {
      // handled on 401
    }
  }

  function statusChipClass(st) {
    if (["ONLINE", "RECOVERED"].includes(st)) return "chip-ok";
    if (["PUMPING", "BATTERY_MESH", "RECOVERING"].includes(st)) return "chip-cyan";
    if (["MESH_REROUTED", "POLYMER_HEALING"].includes(st)) return "chip-violet";
    if (["FRAM_LAST_RESORT"].includes(st)) return "chip-warn";
    return "chip-danger";
  }

  function renderAdmin(s) {
    const modePill = $("sysModePill");
    modePill.textContent =
      s.system_mode === "WIPEOUT"
        ? "TOTAL WIPEOUT"
        : s.system_mode === "RECOVERING"
        ? "RECOVERING"
        : s.system_mode;
    modePill.className = "pill " + (
      s.system_mode === "NORMAL" ? "pill-emerald" :
      s.system_mode === "WIPEOUT" ? "pill-violet" :
      s.system_mode === "RECOVERING" ? "pill-cyan" : "pill-crimson"
    );

    $("scadaPill").textContent = `SCADA: ${s.scada_link}`;
    $("scadaSideText").textContent = s.scada_link;
    $("stepPill").textContent = `STEP #${s.step_num}`;
    $("toggleAutoBtn").textContent = s.auto_sim ? "Pause Auto-Sim" : "Resume Auto-Sim";
    $("whatHappenedText").textContent = s.last_event_banner;

    if (lastBannerSeen && lastBannerSeen !== s.last_event_banner && (s.system_mode === "EMERGENCY" || s.system_mode === "WIPEOUT")) {
      showToast(s.last_event_banner, "danger");
    }
    lastBannerSeen = s.last_event_banner;

    const k = s.kpis;
    $("kElectrocutions").textContent = k.electrocutions_stopped;
    $("kPowerFreed").textContent = `${k.power_freed_kw} kW`;
    $("kJammed").textContent = k.jammed_switches;
    $("kSavedWaiting").textContent = k.saved_locally_waiting;
    $("kRebuilt").textContent = k.rebuilt_from_dead;
    $("kVerified").textContent = k.verified_in_cloud;

    $("rMeshReroutes").textContent = k.mesh_reroutes_total;
    $("rPolymerHealing").textContent = `${k.healing_nodes} active / ${k.polymer_auto_heals_total} healed`;
    $("rSolarKwh").textContent = `${s.solar_energy_kwh} kWh`;
    $("rHydraulicKwh").textContent = `${s.hydraulic_energy_kwh} kWh`;
    $("rFramStatus").textContent = `${k.fram_ok_count}/24 OK (${k.fram_crushed_count} crushed)`;
    $("rRecoveredCount").textContent = k.recovered_nodes;

    $("rainInflowText").textContent =
      `Rain: ${s.rain_mm_hr} mm/hr | Inflow: ${s.water_inflow_kl_min} kL/min | Quake: ${s.seismic_mag > 0 ? "M" + s.seismic_mag : "0.0"}`;

    const avgWater = s.drains.reduce((acc, d) => acc + d.water_level, 0) / s.drains.length;
    const hydSolarKw =
      s.solar_nodes.reduce((a, h) => a + h.solar_kw, 0) +
      s.drains.reduce((a, d) => a + d.hydraulic_kw, 0);
    telemetryHistory.push({
      step: s.step_num,
      water: Math.min(100, avgWater),
      rain: Math.min(100, s.rain_mm_hr),
      power: Math.min(100, hydSolarKw),
    });
    if (telemetryHistory.length > 24) telemetryHistory.shift();

    renderTopologySvg(s);
    renderTelemetryChart();
    renderPowerZones(s);
    renderPumpsTable(s);
    renderRecoveryTable(s);
    renderThreeColumns(s);
    renderAdminAlertsPreview(s);
    if (inspectedNodeId) renderNodeDrawer(s, inspectedNodeId);
  }

  function renderTelemetryChart() {
    const svg = $("telemetryChartSvg");
    if (!svg || telemetryHistory.length === 0) return;

    const w = 900;
    const h = 150;
    const padX = 28;
    const padY = 18;
    const plotW = w - padX * 2;
    const plotH = h - padY * 2;

    const buildPath = (key) =>
      telemetryHistory
        .map((pt, i) => {
          const x = padX + (telemetryHistory.length === 1 ? plotW / 2 : (i / (telemetryHistory.length - 1)) * plotW);
          const y = padY + plotH - (pt[key] / 100) * plotH;
          return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
        })
        .join(" ");

    const gridLines = [25, 50, 75].map((pct) => {
      const y = padY + plotH - (pct / 100) * plotH;
      return `<line x1="${padX}" y1="${y}" x2="${w - padX}" y2="${y}" stroke="rgba(148,163,184,0.14)" stroke-dasharray="4 4" />
              <text x="4" y="${y + 3}" fill="#64748b" font-size="9">${pct}%</text>`;
    }).join("");

    svg.innerHTML = `
      ${gridLines}
      <path d="${buildPath("water")}" fill="none" stroke="#22d3ee" stroke-width="2.4" />
      <path d="${buildPath("rain")}" fill="none" stroke="#f59e0b" stroke-width="2" />
      <path d="${buildPath("power")}" fill="none" stroke="#10b981" stroke-width="2" />
    `;
  }

  function buildNodeMap(s) {
    const map = {};
    [...s.dry_vaults, ...s.solar_nodes, ...s.substations, ...s.drains].forEach((n) => {
      map[n.id] = n;
    });
    return map;
  }

  function renderNodeDrawer(s, nodeId) {
    const map = buildNodeMap(s);
    const n = map[nodeId];
    if (!n) return;
    $("drawerTitle").textContent = `${n.id} • ${n.zone}`;
    const rec = (s.recovery_tracker || []).find((r) => r.id === nodeId);

    const rows = [
      ["Status", n.status],
      ["Elevation", `${n.elevation_m} m`],
      ["Power Source", n.power_source],
    ];
    if (n.water_level !== undefined) {
      rows.push(["Water Level / Wire", `${n.water_level}% • ${n.street_wire_volts}V`]);
      rows.push(["Hydraulic Output", `${n.hydraulic_kw} kW`]);
    }
    if (n.solar_kw !== undefined) {
      rows.push(["Solar Generation", `${n.solar_kw} kW (Battery ${n.battery_pct}%)`]);
    }
    if (n.polymer_health !== undefined) {
      rows.push(["Nanomaterial Polymer", `${n.polymer_health}% (${n.polymer_state})`]);
    }
    if (n.fram_rcc_shield) {
      rows.push(["Underground RCC FRAM", `${n.fram_ok && !n.fram_crushed ? "INTACT" : "CRUSHED"} • ${n.fram_rcc_shield} (${n.fram_temp_c}°C)`]);
    }
    if (n.mesh_route && n.mesh_route.length) {
      rows.push(["Self-Healing Mesh Path", `${n.mesh_status}: ${n.mesh_route.join(" -> ")}`]);
    }
    if (rec) {
      rows.push(["Recovery Progress", `${rec.recovery_progress}% • Time: ${rec.recovery_time_sec !== null ? rec.recovery_time_sec + "s" : "—"}`]);
    }

    $("drawerBody").innerHTML = rows
      .map(
        ([k, v]) => `
        <div class="drawer-kv">
          <span>${esc(k)}</span>
          <strong>${esc(v)}</strong>
        </div>`
      )
      .join("");
    $("nodeDrawer").classList.remove("hidden");
  }

  function renderTopologySvg(s) {
    const svg = $("wardMapSvg");
    const nodeById = buildNodeMap(s);
    const parts = [];

    parts.push(`
      <rect x="14" y="10" width="872" height="62" rx="10" fill="rgba(88, 28, 135, 0.22)" stroke="rgba(168,85,247,0.45)" />
      <text x="26" y="25" fill="#c4b5fd" font-size="10" font-weight="700" letter-spacing="0.06em">
        SAFE HIGH GROUND — DRY-ZONE BACKUP VAULTS &amp; HIGH-ELEVATION SOLAR REPEATERS (NEVER FLOODS)
      </text>
    `);

    const busX = 40 + (s.bmtc_bus_pos / 100) * 760;
    parts.push(`
      <line x1="20" y1="92" x2="880" y2="92" stroke="rgba(148,163,184,0.28)" stroke-width="1.5" stroke-dasharray="5 5" />
      <text x="26" y="86" fill="#94a3b8" font-size="9" font-weight="700">
        OUTER RING ROAD — BMTC BUS CARRIES TRAPPED DATA OUT OF BLACKOUT (${s.bmtc_bus_buffer} buffered)
      </text>
      <g transform="translate(${busX}, 83)">
        <rect width="74" height="17" rx="5" fill="#059669" stroke="#34d399" stroke-width="1" />
        <text x="37" y="12" text-anchor="middle" fill="#ecfdf5" font-size="9" font-weight="800">BMTC BUS</text>
      </g>
    `);

    s.substations.forEach((sub) => {
      const targetVault = sub.id === "S01" || sub.id === "S02" ? nodeById["V-ORR"] : nodeById["V-HSR"];
      const solarNode = sub.id === "S01" || sub.id === "S02" ? nodeById["H01"] : nodeById["H02"];
      if (sub.status !== "DEAD") {
        parts.push(`<line x1="${sub.x}" y1="${sub.y}" x2="${solarNode.x}" y2="${solarNode.y + 14}" stroke="rgba(245,158,11,0.35)" stroke-width="1.4" />`);
        parts.push(`<line x1="${solarNode.x}" y1="${solarNode.y}" x2="${targetVault.x}" y2="${targetVault.y + 12}" stroke="rgba(168,85,247,0.45)" stroke-width="1.5" />`);
      }
    });

    s.drains.forEach((d) => {
      const sub = nodeById[d.substation];
      if (d.status !== "DEAD" && sub.status !== "DEAD") {
        parts.push(`<line x1="${d.x}" y1="${d.y}" x2="${sub.x}" y2="${sub.y + 16}" stroke="rgba(56,189,248,0.22)" stroke-width="1.2" />`);
      } else if (d.mesh_status === "REROUTED" && d.mesh_route && d.mesh_route.length >= 2) {
        for (let i = 0; i < d.mesh_route.length - 1; i++) {
          const a = nodeById[d.mesh_route[i]];
          const b = nodeById[d.mesh_route[i + 1]];
          if (a && b) {
            parts.push(
              `<line class="mesh-reroute-line" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="#c084fc" stroke-width="2" />`
            );
          }
        }
      }
    });

    s.dry_vaults.forEach((v) => {
      parts.push(`
        <g class="map-node" data-node="${v.id}" transform="translate(${v.x - 66}, ${v.y - 11})" style="cursor:pointer;">
          <rect width="132" height="27" rx="7" fill="#581c87" stroke="#c084fc" stroke-width="1.4" />
          <text x="66" y="17" text-anchor="middle" fill="#f3e8ff" font-size="10" font-weight="800">${v.id} Dry Vault (${v.elevation_m}m)</text>
        </g>
      `);
    });

    s.solar_nodes.forEach((h) => {
      parts.push(`
        <g class="map-node" data-node="${h.id}" transform="translate(${h.x - 64}, ${h.y - 11})" style="cursor:pointer;">
          <rect width="128" height="27" rx="7" fill="#78350f" stroke="#fbbf24" stroke-width="1.4" />
          <text x="64" y="17" text-anchor="middle" fill="#fef3c7" font-size="10" font-weight="800">${h.id} Solar (${h.solar_kw}kW)</text>
        </g>
      `);
    });

    s.substations.forEach((sub) => {
      const dead = sub.status === "DEAD";
      const stroke = dead ? "#f43f5e" : sub.status === "BATTERY_MESH" ? "#f59e0b" : "#38bdf8";
      const fill = dead ? "rgba(69, 10, 26, 0.85)" : "rgba(15, 31, 61, 0.94)";
      parts.push(`
        <g class="map-node" data-node="${sub.id}" transform="translate(${sub.x - 56}, ${sub.y - 18})" style="cursor:pointer;">
          <rect width="112" height="36" rx="8" fill="${fill}" stroke="${stroke}" stroke-width="1.8" />
          <text x="56" y="15" text-anchor="middle" fill="#f8fafc" font-size="10" font-weight="800">${sub.id} • ${sub.power_kw}/${sub.max_kw} kW</text>
          <text x="56" y="29" text-anchor="middle" fill="${dead ? "#fda4af" : "#7dd3fc"}" font-size="9" font-weight="700">${sub.status}</text>
        </g>
      `);
    });

    const pumpByDrain = {};
    s.pumps.forEach((p) => { pumpByDrain[p.drain] = p; });

    s.drains.forEach((d) => {
      const dead = d.status === "DEAD" || d.status === "FRAM_LAST_RESORT";
      const pump = pumpByDrain[d.id];
      const pumping = pump && pump.running;
      const healing = d.polymer_state === "AUTO_HEALING";

      let ring = "#22d3ee";
      if (dead) ring = "#64748b";
      else if (d.water_level >= 75) ring = "#f43f5e";
      else if (d.water_level >= 55) ring = "#f59e0b";

      parts.push(`
        <g class="map-node" data-node="${d.id}" transform="translate(${d.x}, ${d.y})" style="cursor:pointer;">
          ${pumping ? `<circle r="21" fill="none" stroke="#10b981" stroke-width="2.2" stroke-dasharray="3 2" />` : ""}
          ${healing ? `<circle r="24" fill="none" stroke="#ec4899" stroke-width="1.6" stroke-dasharray="2 3" />` : ""}
          <circle r="17" fill="${dead ? "#0f172a" : "#0b1930"}" stroke="${ring}" stroke-width="2.2" />
          <text y="-2" text-anchor="middle" fill="#f1f5f9" font-size="9.5" font-weight="800">${d.id}</text>
          <text y="10" text-anchor="middle" fill="${dead ? "#94a3b8" : "#cbd5e1"}" font-size="8.5" font-weight="700">
            ${dead ? (d.fram_ok && !d.fram_crushed ? "FRAM" : "DEAD") : `${Math.round(d.water_level)}%`}
          </text>
        </g>
      `);
    });

    svg.innerHTML = parts.join("");

    const tooltip = $("nodeTooltip");
    svg.querySelectorAll(".map-node").forEach((el) => {
      const id = el.getAttribute("data-node");
      el.addEventListener("click", () => {
        inspectedNodeId = id;
        renderNodeDrawer(s, id);
      });
      el.addEventListener("mouseenter", () => {
        const n = nodeById[id];
        if (!n) return;
        const lines = [
          `<strong>${esc(n.id)}</strong> (${esc(n.zone)} • ${n.elevation_m}m)`,
          `Status: <b>${esc(n.status)}</b> • Click to inspect`,
          `Power: ${esc(n.power_source)}`,
        ];
        if (n.water_level !== undefined) lines.push(`Water: ${n.water_level}% • Wire: ${n.street_wire_volts}V`);
        if (n.polymer_health !== undefined) lines.push(`Polymer: ${n.polymer_health}% (${esc(n.polymer_state)})`);
        tooltip.innerHTML = lines.join("<br>");
        tooltip.classList.remove("hidden");
      });
      el.addEventListener("mousemove", (ev) => {
        const rect = svg.getBoundingClientRect();
        tooltip.style.left = `${Math.min(rect.width - 265, Math.max(8, ev.clientX - rect.left + 14))}px`;
        tooltip.style.top = `${Math.max(8, ev.clientY - rect.top - 18)}px`;
      });
      el.addEventListener("mouseleave", () => tooltip.classList.add("hidden"));
    });
  }

  function renderPowerZones(s) {
    const cards = [];
    s.dry_vaults.forEach((v) => {
      cards.push(`
        <div class="sub-card">
          <div class="sub-card-top"><span>${esc(v.name)}</span><span class="chip chip-violet">DRY ZONE</span></div>
          <div class="bar-track"><div class="bar-fill" style="width:100%; background:#a855f7;"></div></div>
          <div class="sub-meta">Elev: ${v.elevation_m}m • ${v.power_kw} kW • ${esc(v.power_source)}</div>
        </div>
      `);
    });
    s.solar_nodes.forEach((h) => {
      cards.push(`
        <div class="sub-card">
          <div class="sub-card-top"><span>${esc(h.name)}</span><span class="chip chip-warn">HIGH SOLAR</span></div>
          <div class="bar-track"><div class="bar-fill" style="width:${h.battery_pct}%; background:#f59e0b;"></div></div>
          <div class="sub-meta">Elev: ${h.elevation_m}m • Solar: ${h.solar_kw} kW • Batt: ${h.battery_pct}%</div>
        </div>
      `);
    });
    s.substations.forEach((sub) => {
      const dead = sub.status === "DEAD";
      const pct = dead ? 0 : Math.min(100, (sub.power_kw / sub.max_kw) * 100);
      cards.push(`
        <div class="sub-card">
          <div class="sub-card-top"><span>${esc(sub.id)} (${esc(sub.ward)})</span><span class="chip ${statusChipClass(sub.status)}">${esc(sub.status)}</span></div>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%; background:${dead ? "#f43f5e" : "#22d3ee"};"></div></div>
          <div class="sub-meta">Power: ${sub.power_kw}/${sub.max_kw} kW • Batt: ${sub.battery_pct}% • Hyd: ${sub.hydraulic_kw} kW</div>
          <div class="sub-meta">Polymer: ${sub.polymer_health}% (${esc(sub.polymer_state)}) • FRAM: ${sub.fram_ok ? "INTACT" : "LOST"}</div>
        </div>
      `);
    });
    $("powerZonesGrid").innerHTML = cards.join("");
  }

  function renderPumpsTable(s) {
    const drainMap = {};
    s.drains.forEach((d) => { drainMap[d.id] = d; });
    let running = 0;
    let jammed = 0;
    const rows = s.pumps.map((p) => {
      if (p.running) running++;
      if (p.jammed) jammed++;
      const d = drainMap[p.drain];
      const wireSafe = d.street_wire_volts === 0;
      const decisionCls = p.jammed ? "chip-danger" : p.running ? "chip-ok" : "chip-muted";
      return `
        <tr>
          <td><strong>${esc(p.id)}</strong> <span class="log-sub">(${esc(p.substation)})</span></td>
          <td>${esc(p.drain)}</td>
          <td><strong class="${d.water_level >= 75 ? "crimson" : d.water_level >= 55 ? "amber" : "cyan"}">${d.water_level}%</strong></td>
          <td><span class="chip ${wireSafe ? "chip-danger" : "chip-cyan"}">${wireSafe ? "0V SAFE CUTOFF" : "230V Live"}</span></td>
          <td>${esc(p.power_source)}</td>
          <td>${p.motor_amps}A <span class="log-sub">(rated ${p.rated_amps}A)</span></td>
          <td>${p.runtime_sec} sec</td>
          <td>&#8627; ${esc(p.backup_partner)}</td>
          <td><span class="chip ${decisionCls}">${esc(p.decision)}</span></td>
        </tr>
      `;
    });
    $("pumpSummaryBadge").textContent = `${running} Running • ${jammed} Jammed • Auto-Pump >=55%`;
    $("pumpsTableBody").innerHTML = rows.join("");
  }

  function renderRecoveryTable(s) {
    const filter = $("recoveryFilter").value;
    let rows = s.recovery_tracker || [];
    if (filter === "AFFECTED") {
      rows = rows.filter((r) => r.status !== "ONLINE" || r.recovery_time_sec !== null || r.polymer_health < 100);
    } else if (filter === "HIGH_DRY") {
      rows = rows.filter((r) => r.zone === "DRY_ZONE" || r.zone === "HIGH_ELEVATION");
    }

    $("recoveryTableBody").innerHTML = rows
      .map((r) => {
        const timeStr = r.recovery_time_sec !== null ? `${r.recovery_time_sec}s` : "—";
        const polyCls = r.polymer_state === "AUTO_HEALING" ? "chip-violet" : r.polymer_state === "DAMAGED" ? "chip-danger" : "chip-ok";
        return `
          <tr>
            <td><strong>${esc(r.id)}</strong></td>
            <td>${esc(r.zone)} <span class="log-sub">(${r.elevation_m}m)</span></td>
            <td>${esc(r.power_source)}</td>
            <td><span class="chip ${polyCls}">${r.polymer_health}% • ${esc(r.polymer_state)}</span></td>
            <td><span class="chip ${r.fram_ok ? "chip-ok" : "chip-danger"}">${r.fram_ok ? "RCC FRAM OK" : "CRUSHED"}</span></td>
            <td>
              <div style="display:flex;align-items:center;gap:6px;">
                <div class="bar-track" style="width:70px;">
                  <div class="bar-fill" style="width:${r.recovery_progress}%;background:#10b981;"></div>
                </div>
                <span>${r.recovery_progress}%</span>
              </div>
            </td>
            <td><strong>${timeStr}</strong></td>
            <td><span class="chip ${statusChipClass(r.status)}">${esc(r.status)}</span></td>
          </tr>
        `;
      })
      .join("");
  }

  function renderThreeColumns(s) {
    const k = s.kpis;
    $("col1Badges").innerHTML = `
      <span class="chip chip-warn">Waiting Upload: ${k.saved_locally_waiting}</span>
      <span class="chip chip-danger">Wiped Nodes: ${k.wiped_nodes}</span>
      <span class="chip chip-ok">RCC FRAM OK: ${k.fram_ok_count}</span>
      <span class="chip chip-muted">Crushed: ${k.fram_crushed_count}</span>
    `;
    $("localLogsList").innerHTML = (s.local_logs || [])
      .map(
        (ev) => `
        <div class="log-item ${ev.badge.includes("WIPED") ? "wiped" : ""}">
          <div class="log-top"><span>#${ev.seq} • ${esc(ev.node_id)}</span><span class="${ev.badge.includes("WIPED") ? "crimson" : "cyan"}">${esc(ev.badge)}</span></div>
          <div>${esc(ev.summary)}</div>
          <div class="log-sub">Step ${ev.step} • SHA256:${esc(ev.sha256)}</div>
        </div>`
      )
      .join("");

    $("col2Badges").innerHTML = `
      <span class="chip chip-violet">RAID Math Pairs: ${s.xor_pairs.length}</span>
      <span class="chip chip-danger">Mayday Alerts: ${s.mayday_alerts.length}</span>
      <span class="chip chip-ok">On BMTC Bus: ${s.bmtc_bus_buffer}</span>
    `;
    $("vaultLogsList").innerHTML = (s.xor_pairs || [])
      .map(
        (pair) => `
        <div class="log-item vault">
          <div class="log-top"><span>Backup Pair #${pair.pair_id} @ ${esc(pair.vault)}</span><span class="${pair.status === "REBUILT" ? "violet" : "cyan"}">${esc(pair.status)}</span></div>
          <div class="log-sub">Protects: ${esc(pair.formula)}</div>
        </div>`
      )
      .join("");

    const blindEl = $("cloudBlindBanner");
    if (!s.cloud_online) {
      blindEl.classList.remove("hidden");
      blindEl.textContent = "CLOUD BLIND: Offline during blackout. New events are safely held on RCC FRAM, dry vaults & BMTC bus!";
    } else {
      blindEl.classList.add("hidden");
    }

    $("cloudLogsList").innerHTML = (s.cloud_logs || [])
      .map(
        (ev) => `
        <div class="log-item cloud">
          <div class="log-top"><span>#${ev.seq} • ${esc(ev.node_id)}</span><span class="emerald">${esc(ev.badge)}</span></div>
          <div>${esc(ev.summary)}</div>
          <div class="log-sub">Verified SHA256:${esc(ev.sha256)}</div>
        </div>`
      )
      .join("");
  }

  function renderAdminAlertsPreview(s) {
    $("adminAlertsPreview").innerHTML = (s.threat_alerts || [])
      .map(
        (a) => `
        <div class="alert-card ${esc(a.severity)}">
          <div class="alert-card-head">
            <strong>${esc(a.title)}</strong>
            <span class="chip ${a.severity === "CRITICAL" ? "chip-danger" : a.severity === "HIGH" ? "chip-warn" : "chip-ok"}">${esc(a.type)}</span>
          </div>
          <p>${esc(a.message)}</p>
          <div class="alert-meta">${esc(a.ward)} • ${esc(a.timestamp)}</div>
        </div>`
      )
      .join("");
  }

  document.querySelectorAll(".act-btn[data-action]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const action = btn.getAttribute("data-action");
      try {
        const res = await api("/api/admin/action", {
          method: "POST",
          body: JSON.stringify({ action }),
        });
        lastAdminState = res.state;
        renderAdmin(res.state);
        showToast(res.message, action === "restore_all" ? "info" : "warn");
      } catch (err) {
        showToast(err.message, "danger");
      }
    });
  });

  $("toggleAutoBtn").addEventListener("click", async () => {
    await api("/api/admin/toggle-auto", { method: "POST" });
    fetchAdminState();
  });

  $("nextStepBtn").addEventListener("click", async () => {
    const state = await api("/api/admin/step", { method: "POST" });
    lastAdminState = state;
    renderAdmin(state);
  });

  $("judgeDemoBtn").addEventListener("click", async () => {
    const res = await api("/api/admin/action", {
      method: "POST",
      body: JSON.stringify({ action: "judge_demo" }),
    });
    lastAdminState = res.state;
    renderAdmin(res.state);
    showToast("1-Click Demo executed across all NeroX resilience layers", "warn");
  });

  $("resetBtn").addEventListener("click", async () => {
    const res = await api("/api/admin/action", {
      method: "POST",
      body: JSON.stringify({ action: "reset" }),
    });
    lastAdminState = res.state;
    renderAdmin(res.state);
    showToast("Simulation reset to nominal state");
  });

  $("copyJudgeLinkBtn").addEventListener("click", async () => {
    const url = `${window.location.origin}/?demo=judge`;
    try {
      await navigator.clipboard.writeText(url);
      showToast(`Copied Judge Live Demo Link: ${url}`);
    } catch (_) {
      showToast(`Judge Demo Link: ${url}`);
    }
  });

  $("recoveryFilter").addEventListener("change", () => {
    if (lastAdminState) renderRecoveryTable(lastAdminState);
  });

  $("broadcastForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/api/admin/broadcast", {
        method: "POST",
        body: JSON.stringify({
          severity: $("bcSeverity").value,
          ward: $("bcWard").value.trim(),
          title: $("bcTitle").value.trim(),
          message: $("bcMessage").value.trim(),
        }),
      });
      $("bcTitle").value = "";
      $("bcMessage").value = "";
      lastAdminState = res.state;
      renderAdmin(res.state);
      showToast("Alert broadcast delivered to Citizen Portal");
    } catch (err) {
      showToast(err.message, "danger");
    }
  });

  async function boot() {
    const params = new URLSearchParams(window.location.search);
    const demoMode = params.get("demo");
    if (demoMode === "judge" || demoMode === "citizen") {
      try {
        const data = await api(`/api/demo/session?mode=${encodeURIComponent(demoMode)}`, { method: "POST" });
        authToken = data.token;
        localStorage.setItem(TOKEN_KEY, authToken);
        showToast(demoMode === "judge" ? "Judge Live Demo Activated" : "Citizen Portal Live Demo Activated", "warn");
        enterPortal(data);
        return;
      } catch (_) {
        // fallback to normal auth
      }
    }
    if (!authToken) return;
    try {
      const me = await api("/api/auth/me");
      enterPortal(me);
    } catch (_) {
      logoutLocal();
    }
  }

  boot();
})();
