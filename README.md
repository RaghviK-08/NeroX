# NeroX • Resilient Flood, Seismic & Self-Healing Mesh City Brain

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/RaghviK-08/NeroX)

**Live Deployment:** [nerox-city-brain-qt2l.onrender.com](https://nerox-city-brain-qt2l.onrender.com/)  
**Target Basin:** Bellandur Watershed • Bengaluru (`Bellandur`, `Ecospace`, `Iblur`, `Agara`)

> **What Makes NeroX Special:** Conventional smart-city systems go blind the moment a storm knocks out cellular towers and grid substations—leaving live 230V wires submerged in floodwater and losing critical disaster telemetry. **NeroX flips the architecture:** edge nodes make life-saving electrical and hydraulic decisions in **< 15 ms with zero cloud connectivity**, harvest power directly from the floodwater itself, heal physical and RF damage autonomously, and guarantee **zero-data-loss SHA-256 recovery** even after a total basin wipeout.

---

## Instant Live Demo Links for Judges

| Portal Mode | Live URL | Experience |
| :--- | :--- | :--- |
| **Judge Full Command Center Auto-Demo** | `https://nerox-city-brain-qt2l.onrender.com/?demo=judge` | Auto-signs in as Administrator and triggers the live multi-disaster + self-healing showcase |
| **Citizen Threat & Flood Watch Portal** | `https://nerox-city-brain-qt2l.onrender.com/?demo=citizen` | Opens **NeroX Public Watch** with live ward warnings, seismic PGA readings & dry shelters |
| **Role Selector & Login Screen** | `https://nerox-city-brain-qt2l.onrender.com/` | Instant 1-click sign-in cards for City Ops Admins & Citizen Watch |

*(Works identically with `https://<your-app-url>` on any newly deployed Render instance.)*

---

## Why NeroX Is Different: Legacy Grid vs. NeroX City Brain

| Failure Mode | Legacy Smart-City Telemetry | NeroX Autonomous City Brain |
| :--- | :--- | :--- |
| **Submerged Street Power Lines** | Stay energized at 230V during cloud-to-SCADA outages, causing fatal electrocutions | **< 15 ms local edge cutoff to `0V`** at `>= 75%` water level; freed streetlight power is diverted straight to sump pumps |
| **Grid & Cellular Blackout** | Sensors and relays go offline; pumps stall without remote commands | **Zoned Solar PV + Hydraulic Flood Turbines + Self-Healing RF Mesh** keep drainage and routing alive off-grid |
| **Sump Pump Motor Jam** | Pump burns out or stalls silently, flooding the ward | **Real-time current sensing (`> 18A` stall threshold)** auto-switches drainage load to a paired backup pump |
| **Physical / Seismic Casing Damage** | Water ingress destroys PCB traces; requires manual field replacement | **Nanomaterial & self-healing polymers** autonomously seal micro-fractures and restore conductive traces |
| **Catastrophic Node Wipeout** | Blackout telemetry is permanently lost | **4-Layer Zero-Loss Pipeline** (Underground RCC FRAM + Dry-Vault XOR RAID + Bus Mule + Drone Scan) reconstructs 100% of data |

---

## Core Architecture & Specialities

### 1. Autonomous Edge Safety & Active Drainage (`< 15 ms` Local Loop)
* **Automated Sump Pumping (`>= 55%` Water Level):** 12 distributed sump pumps engage locally without waiting for cloud or SCADA round-trips.
* **0V Electrocution Cutoff (`>= 75%` Flood Surge):** Cuts 230V street lines to `0V` in `< 15 ms` and reallocates freed streetlight kW directly to active drainage pumps.
* **Motor Stall Protection & Backup Bypass (`> 18A`):** Continuously monitors pump amperage, isolating jammed impellers and rerouting flow to backup pumps automatically.

### 2. Three-Tier Zoned Power & 32-Node Basin Topology
* **Dry-Zone Backup Vaults (`V-ORR`, `V-HSR`):** Positioned on high ground that never floods; host off-site RAID XOR parity shards and verified public relief shelters.
* **High-Elevation Solar Repeaters (`H01`, `H02`):** Run on **Solar PV + LiFePO4 batteries** to maintain long-range mesh backbone links during total substation blackouts.
* **Low-Elevation Drain Nodes (`D01`–`D24`):** Harvest **hydraulic pressure (`hydraulic_kw`)** directly from rushing floodwater to extend node runtime as storm intensity rises.

### 3. Self-Healing RF Mesh & Nanomaterial Polymers
* **Dynamic Multi-Hop Rerouting:** Detects dead substations or submerged relays and instantly re-computes mesh paths via surviving neighbors, high-elevation solar nodes, and dry vaults.
* **Nanomaterial Polymer Self-Healing:** Tracks per-node polymer repair progress (`0% -> 100%`) after seismic shock or debris impact, eliminating single-storm hardware attrition.

### 4. Four-Layer Zero-Data-Loss Telemetry Reconstruction
Even if all 32 surface nodes are wiped out simultaneously, NeroX guarantees zero telemetry gaps:
1. **Local SQLite WAL + Underground RCC FRAM:** Heat-resistant, reinforced-concrete-armored underground **FRAM** operates at near-zero power as the last surviving node retaining storm logs.
2. **Dry-Vault XOR RAID Math (2–5 km Away):** High-ground vaults solve XOR parity shards to mathematically rebuild missing packets from dead drain nodes.
3. **BMTC Bus Data Mule & Drone FRAM Scan:** Passing transit buses sweep trapped blackout bundles while post-storm drones wirelessly read underground RCC FRAM chips.
4. **Physics Interpolation & SHA-256 Cloud Verification:** Fills any crushed intervals and reconciles all four layers into the City Cloud with a verified zero-gap SHA-256 audit trail.

### 5. Interactive Disaster Lab & NeroX AI Co-Pilot
* **6 One-Click Disaster Injectors:**
  1. *Cut Power & Internet* (Solar + Hydraulic + Mesh failover)
  2. *Heavy Flood Surge (75%)* (`0V` wire cutoff + auto-pumps + citizen alert)
  3. *Jam a Water Pump* (`> 18A` stall detection + backup partner switch)
  4. *Kill Substation `S02` + 6 Drains* (Mesh reroute + Polymer heal + XOR rebuild)
  5. *Wipe Out ALL Nodes* (Underground RCC FRAM last-node survival)
  6. *Earthquake (M5.4)* (Seismic PGA spike + alert dispatch + Polymer auto-heal)
* **Legacy Benchmark Comparison:** Includes a built-in *"Compare Old System: Naive 70% Relays (Transformer Brownout)"* mode to contrast NeroX against conventional automation.
* **NeroX AI Co-Pilot:** Provides **Cascade Forecasts**, **Ops vs. Citizen Dual-Lens** briefings, **FRAM / XOR / SHA-256 Forensic Trails**, and **Red-Team Single-Point-of-Failure Audits**.

### 6. Dual-Role Portals (City Ops + Public Watch)
* **Administrator Command Center:** Live interactive 32-node ward topology map, node telemetry inspector, live GPS field map, rolling 24-tick basin charts, per-node recovery stage timer, and ward-targeted alert broadcaster (`ADVISORY`, `HIGH WARNING`, `CRITICAL EMERGENCY`).
* **NeroX Public Watch (Citizen Portal):** Real-time basin rainfall (`mm/hr`), peak drain water level (`%`), continuous seismic sensor (`PGA`), ward-specific safety advisories, open dry-zone shelter routing, and verified emergency bulletins.

---

## Portal Roles & Demo Credentials

| Role | Access Scope | Demo Credentials |
| :--- | :--- | :--- |
| **Administrator (City Ops)** | Full command center, disaster injection, pump & mesh telemetry, recovery tracker, alert dispatch & AI Co-Pilot | `admin` / `nerox2026` *(or 1-click cards: `ridhima`, `pritika`, `raghvi`)* |
| **Citizen / Public Watch** | Live flood & earthquake alerts, ward safety levels, dry-zone shelters & official news feed | `citizen` / `floodwatch2026` |

---

## Quick Start (Local Development)

```bash
pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
