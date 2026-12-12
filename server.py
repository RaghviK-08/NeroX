import os
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from google import genai
from google.genai import types

load_dotenv()

app = FastAPI(title="NeroX City Brain")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CityBrainRequest(BaseModel):
    user_prompt: str = "Analyze current grid, predict cascade risks, reconstruct recovery path, and red-team weak points."
    telemetry: dict = {}


class SimulatedTriggers(BaseModel):
    rain_mm_hr: float = Field(description="Suggested rain rate in mm/hr.")
    water_level_pct: float = Field(description="Suggested peak drain water %.")
    seismic_g: float = Field(description="Suggested PGA tremor in g.")
    jam_pump: bool = Field(description="True if scenario implies a pump failure.")
    cut_power: bool = Field(description="True if scenario implies grid blackout.")


class UnifiedCityBrainResponse(BaseModel):
    source: str
    cascade_forecast: str
    simulated_triggers: SimulatedTriggers
    city_ops_actions: list[str]
    citizen_advisory: str
    forensic_recovery_plan: str
    red_team_bottleneck: str
    red_team_upgrade: str


@app.post("/api/city-brain", response_model=UnifiedCityBrainResponse)
def run_city_brain(req: CityBrainRequest):
    t = req.telemetry or {}
    rain = float(t.get("rain_mm_hr", 14.0))
    water = float(t.get("peak_water_pct", 32.0))
    seismic = float(t.get("seismic_g", 0.02))

    # Safe backup response if API key is missing or slow during demo
    fallback = UnifiedCityBrainResponse(
        source="deterministic-fallback",
        cascade_forecast=(
            f"At {rain} mm/hr rain and {water}% drain level, pumps engage at >=55% and "
            "street wires isolate to 0V at >=75% to prevent electrocution."
        ),
        simulated_triggers=SimulatedTriggers(
            rain_mm_hr=rain,
            water_level_pct=water,
            seismic_g=seismic,
            jam_pump=bool(t.get("jammed_pumps", 0)),
            cut_power=False,
        ),
        city_ops_actions=[
            "Verify auto-pump engagement >=55% and backup partner switchover on any jammed pump.",
            "Confirm 0V street-line cutoff on >=75% nodes and balance solar vs. hydraulic power zones.",
        ],
        citizen_advisory=(
            "Normal caution advised: avoid waterlogged underpasses and downed wires. "
            "Dry-zone shelters V-ORR and V-HSR remain open if water levels rise."
        ),
        forensic_recovery_plan=(
            "Stage 1: Hold blackout packets in SQLite WAL + underground RCC FRAM. "
            "Stage 2: Reconstruct via Dry-Vault XOR shards + BMTC bus mule, then verify SHA-256 zero-gap integrity."
        ),
        red_team_bottleneck="Simultaneous loss of adjacent low-elevation drains before bus-mule check-in increases reliance on XOR shard reconstruction.",
        red_team_upgrade="Pre-position autonomous drone FRAM relays on high-elevation solar nodes when rainfall exceeds 40 mm/hr.",
    )

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return fallback

    prompt = (
        f"Operator Request: {req.user_prompt}\n"
        f"Current Telemetry: {req.telemetry}\n\n"
        "Return structured JSON covering: cascade_forecast, simulated_triggers, "
        "city_ops_actions, citizen_advisory, forensic_recovery_plan, red_team_bottleneck, and red_team_upgrade."
    )

    try:
        client = genai.Client(api_key=api_key)
        res = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=(
                    "You are NeroX City Brain's autonomous resilience co-pilot for Bellandur, Ecospace, Iblur, and Agara. "
                    "Ground every value in the provided telemetry and NeroX thresholds (>=55% pump ON, >=75% 0V cutoff)."
                ),
                response_mime_type="application/json",
                response_schema=UnifiedCityBrainResponse,
                temperature=0.35,
            ),
        )
        parsed = UnifiedCityBrainResponse.model_validate_json(res.text)
        parsed.source = "gemini-2.5-flash"
        return parsed
    except Exception:
        return fallback


# Serves your existing index.html, CSS, and JS files automatically
app.mount("/", StaticFiles(directory=".", html=True), name="static")