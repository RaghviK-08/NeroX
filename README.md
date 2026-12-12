# NeroX • Resilient Flood, Seismic & Self-Healing Mesh City Brain

An autonomous flood drainage, seismic alerting, self-healing RF mesh, and zero-data-loss telemetry platform built with FastAPI, SQLite WAL, and an interactive web command center.

## Key Capabilities
- **Automated Water Pumping & 0V Safety Cutoff**: Sump pumps auto-engage when drain water reaches `>= 55%`; street power lines cut to `0V` at `>= 75%` to prevent electrocutions, with automatic backup pump bypass on motor stall (`>18A`).
- **Zoned Power Architecture**:
  - **Dry-Zone Backup Vaults (`V-ORR`, `V-HSR`)** on safe high ground.
  - **High-Elevation Solar Nodes (`H01`, `H02`)** running on Solar PV + LiFePO4 batteries.
  - **Low-Elevation Drain Nodes (`D01`–`D24`)** harvesting **hydraulic pressure** (`hydraulic_kw`) from floodwater flow alongside grid/battery power.
- **Self-Healing RF Mesh**: Dynamically reroutes around dead substations and drains via surviving neighbors, high-elevation solar repeaters, and dry vaults.
- **Underground RCC + Heat-Resistant FRAM**: Acts as the last surviving non-volatile node collecting telemetry during catastrophic wipeouts.
- **Nanomaterial & Self-Healing Polymers**: Autonomous casing and trace healing on physical/seismic damage without manual hardware replacement.
- **Water-Rise & Earthquake Alert Engine + Role-Based Portals**:
  - **Administrator (`admin` / `nerox2026`)**: Full command center, topology map, disaster injection, data reclamation, recovery stage timer per node, and alert broadcaster.
  - **Citizen / User (`citizen` / `floodwatch2026`)**: Restricted to live flood/earthquake threat alerts, ward safety advisories, safe shelters, and flood updates/news.

## Quick Start
```powershell
pip install fastapi uvicorn pydantic
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000` in your browser.

## Run Tests
```powershell
python -m unittest discover -s tests -v
```
