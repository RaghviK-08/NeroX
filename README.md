# NeroX • Resilient Flood, Seismic & Self-Healing Mesh City Brain

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/RaghviK-08/NeroX)

**Live Deployment:** [nerox-city-brain-qt2l.onrender.com](https://nerox-city-brain-qt2l.onrender.com/)

> An autonomous urban flood drainage, seismic alerting, self-healing RF mesh, and zero-data-loss telemetry platform built with **FastAPI**, **SQLite WAL**, and a dual-role **Web Command Center**—engineered to operate and retain telemetry even during total grid and internet blackouts.

---

## Ready-Made Live Demo Links for Judges

Use the live deployment or your own Render instance for instant, one-click role switching:

| Portal Mode | Live URL | What It Opens |
| :--- | :--- | :--- |
| **Judge Command Center Auto-Demo** | `https://nerox-city-brain-qt2l.onrender.com/?demo=judge` | Auto-signs in as Administrator and runs the multi-disaster + self-healing showcase |
| **Citizen Threat & Flood Portal** | `https://nerox-city-brain-qt2l.onrender.com/?demo=citizen` | Opens the public **NeroX Public Watch** portal with live warnings, shelters & news |
| **Role Selector & Login Screen** | `https://nerox-city-brain-qt2l.onrender.com/` | Instant 1-click sign-in cards for City Ops Admins & Citizen Watch |

*(Replacing the domain with `https://<your-app-url>` works identically on any fresh Render deployment.)*

---

## Core Architecture & Key Capabilities

### 1. Autonomous Edge Safety & Pumping (`< 15 ms` Local Response)
* **Automated Sump Pumping (`>= 55%` Water Level):** Engages 12 distributed drain pumps locally with zero cloud dependency.
* **0V Electrocution Cutoff (`>= 75%` Surge):** Cuts 230V street power lines to `0V` in `< 15 ms` to prevent waterborne electrocutions and redirects freed streetlight power to drainage pumps.
* **Automatic Pump Jam Bypass (`> 18A` Stall):** Detects motor stalls in real time and shifts drainage load to a paired backup pump.

### 2. Zoned Power & 32-Node Basin Topology (Bellandur, Ecospace, Iblur & Agara)
* **Dry-Zone Backup Vaults (`V-ORR`, `V-HSR`):** High-ground safe hubs hosting RAID XOR parity shards and dry relief shelters.
* **High-Elevation Solar Nodes (`H01`, `H02`):** Solar PV + LiFePO4 battery repeaters sustaining mesh routing during grid collapse.
* **Low-Elevation Drain Nodes (`D01`–`D24`):** Harvest **hydraulic pressure (`hydraulic_kw`)** directly from floodwater flow alongside grid/battery reserves.

### 3. Self-Healing RF Mesh & Nanomaterial Polymers
* **Dynamic Multi-Hop Rerouting:** Automatically routes packets around dead substations and flooded drains via surviving neighbors, solar repeaters, and dry vaults.
* **Nanomaterial Polymer Self-Healing:** Tracks autonomous casing and trace recovery on physical or seismic damage without manual hardware replacement.

### 4. Four-Layer Zero-Data-Loss Telemetry Pipeline
1. **Local SQLite WAL + Underground RCC FRAM:** Heat-resistant, RCC-armored underground FRAM acts as the last surviving zero-power node during catastrophic wipeouts.
2. **Dry-Vault XOR RAID Math:** Reconstructs lost telemetry from dead nodes using parity shards stored 2–5 km away on high ground.
3. **BMTC Bus Data Mule & Drone FRAM Scan:** Sweeps trapped blackout bundles and reads underground FRAM chips post-storm.
4. **SHA-256 Verified Cloud Reconciliation:** Rebuilds a zero-gap timeline in the City Cloud once connectivity returns.

### 5. Interactive Disaster Simulator & NeroX AI Co-Pilot
* **6 Fault & Disaster Injectors:** Grid/Internet Cut, 75% Flood Surge, Pump Jam, Substation `S02` + 6-Drain Wipeout, Total Node Wipeout, and M5.4 Earthquake.
* **NeroX AI Co-Pilot:** Runs **Cascade Forecasts**, **Ops vs. Citizen Dual-Lens** briefings, **FRAM / XOR / SHA-256** forensic trails, and **Red-Team** single-point-of-failure audits.

---

## Portal Roles & Demo Credentials

| Role | Access Level | Demo Credentials |
| :--- | :--- | :--- |
| **Administrator (City Ops)** | Full topology map, disaster injection, pump controls, recovery timer, alert broadcaster & AI Co-Pilot | `admin` / `nerox2026` *(or 1-click cards: `ridhima`, `pritika`, `raghvi`)* |
| **Citizen / Public Watch** | Live rainfall, peak drain %, PGA tremor sensor, ward safety advisories, dry-zone shelters & verified bulletins | `citizen` / `floodwatch2026` |

---

## Quick Start (Local Development)

```bash
pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
