# NeroX (GridPulse) — Offline Autonomous Microgrid & Storm-Water Brain

**Team AI Bandits (BMSCE):** Raghvi Kachhawa • Ridhima Sheregara • Pritika Mishra  
**Track 2 • PS 5: A Local City Brain (Bellandur Low-Lying Ward)**

## What Is Built & Working

1. **Cross-Utility Edge Reflex & Contract Net Load Bargaining (`app/negotiator.py`)**
   - Hard electrocution safety cutoff: trips street feeders (`0V SAFE CUTOFF`) at `>= 75%` water or rapid rise.
   - Contract Net kW auction: sheds non-critical streetlights (`+18 kW`) during blackouts and staggers sump pump starts (`max 2/substation/tick`) to prevent inrush brownouts.
   - Rejected baseline comparison: toggle **Naive 70% Threshold Relays** to observe simultaneous pump startup inrush brownouts.
   - Motor stall failover: detects overcurrent stall and shifts `12 kW` tokens to adjacent bypass pumps.

2. **4-Layer "Unkillable Data" Persistence & Recovery (`app/storage.py` + `app/raid.py`)**
   - **Layer 1 — Edge SQLite WAL (`data/edge_store.db`):** `PRAGMA journal_mode=WAL` + `synchronous=FULL` + SHA-256 hash chaining (`prev_hash -> curr_hash`) + 2-phase `PENDING -> SYNCED` ACK.
   - **Layer 2 — City-Wide XOR RAID + Dry-Zone Perimeter Vaults (`data/perimeter_vault.db`):** Real byte-level XOR parity shards (`A ^ B = P`) pushed outside the flood bowl to `V-ORR` and `V-HSR`, plus P-Wave Mayday bursts before destruction.
   - **Layer 3 — BMTC Bus Data Mule + Zero-Power FRAM Pills (`NFC Drone`):** Moving `BMTC-500D` sweeps shards out of dead zones; `DRONE-01` harvests un-crushed zero-power IP68 FRAM pills from dead/flooded nodes.
   - **Layer 4 — Boundary Physics Reconstruction:** Fills any silent cataclysm/earthquake gap via Mass Conservation (`Inflow - Outflow`) + Upstream `11 kV` fault load drops (`BOUNDARY_PHYSICS_INFERRED`).

3. **Offline-Ready Ward Ops Dashboard (`static/index.html`, `static/app.js`, `static/styles.css`)**
   - Zero external CDNs (works 100% offline at hackathon venues).
   - Interactive Bellandur SVG map, 12-Pump Amps/Voltage/Runtime monitor, Chaos & Recovery controls, 3-column live SQLite pipeline, Storm Rewind Slider, and **1-Click Guided Judge Demo**.

## Run Locally (1-Click!)

Double-click **`Start_GridPulse.bat`** — it automatically finds Python, starts the server, and opens `http://127.0.0.1:8000` in your browser!

To run the automated verification suite, double-click **`Run_Tests.bat`** (or run):

```powershell
python -m unittest discover -s tests -v
```
