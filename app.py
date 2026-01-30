"""
EV vs Petrol Cost Comparison App (Gradio)
- Official-first spec scraping where possible
- Customer-style cost comparison across US, Canada, London(UK), Lagos(Nigeria)
"""

from __future__ import annotations

import re
import math
import json
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Tuple

import requests
import pandas as pd
import gradio as gr
from bs4 import BeautifulSoup


# -----------------------------
# Config + defaults
# -----------------------------

USER_AGENT = "Mozilla/5.0 (compatible; EVCostCompareBot/1.0; +https://example.com/bot)"
TIMEOUT = 25

# Default tariffs (high/benchmark)
# US: Hawaii high average ~39.74¢/kWh
# Canada: Ontario TOU on-peak 20.3¢/kWh (Toronto Hydro)
# UK: Ofgem cap 27.69p/kWh (Jan–Mar 2026)
# Lagos: Eko Disco Band A ₦209.50/kWh
DEFAULT_ELECTRICITY_RATES = {
    "US (High - Hawaii avg)": {"value": 0.3974, "unit": "USD/kWh"},
    "Canada (Ontario on-peak)": {"value": 0.2030, "unit": "CAD/kWh"},
    "London, UK (Ofgem cap)": {"value": 0.2769, "unit": "GBP/kWh"},
    "Lagos, Nigeria (Eko Band A)": {"value": 209.50, "unit": "NGN/kWh"},
}

# Default fuel prices
# US $/gal (regular), others per liter
DEFAULT_FUEL_PRICES = {
    "US (Regular)": {"value": 2.81, "unit": "USD/gal"},
    "Canada (Regular)": {"value": 1.54, "unit": "CAD/L"},
    "London, UK (Petrol)": {"value": 1.32, "unit": "GBP/L"},
    "Lagos, Nigeria (PMS)": {"value": 850.0, "unit": "NGN/L"},
}

DEFAULT_KM_PER_YEAR = 15000
DEFAULT_CHARGING_LOSS = 1.10  # 10% losses


# -----------------------------
# Data models
# -----------------------------

@dataclass
class Vehicle:
    brand: str
    model: str
    powertrain: str  # "EV" or "ICE"
    # For EV:
    kwh_per_100km: Optional[float] = None
    # For ICE:
    mpg_combined: Optional[float] = None

    def to_row(self) -> Dict:
        return asdict(self)


# -----------------------------
# Helpers: units + conversions
# -----------------------------

def mpg_to_l_per_100km(mpg: float) -> float:
    # 235.215 is standard conversion constant for US mpg
    return 235.215 / mpg

def usd_per_gal_to_usd_per_liter(usd_per_gal: float) -> float:
    return usd_per_gal / 3.785411784

def safe_float(x: str) -> Optional[float]:
    try:
        return float(x)
    except Exception:
        return None


# -----------------------------
# Scrapers (official-first)
# -----------------------------

def fetch_url(url: str) -> str:
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp.text

def parse_tesla_power_consumption_wltp() -> List[Vehicle]:
    """
    Tesla support page contains a table with "Combined power consumption WLTP (kWh/100km)".
    We'll scrape it and keep models we recognize.
    """
    url = "https://www.tesla.com/en_qa/support/power-consumption"
    html = fetch_url(url)
    soup = BeautifulSoup(html, "html.parser")

    text = soup.get_text("\n", strip=True)

    # Rough extraction approach:
    # Look for patterns like: "Model S ... 17.5"
    # We'll map known model names to found kWh/100km.
    model_names = ["Model 3", "Model Y", "Model S", "Model X"]
    vehicles: List[Vehicle] = []

    for name in model_names:
        # Find nearest number after the model name that looks like kWh/100km (e.g., 17.5)
        # This is heuristic; Tesla page layout can change.
        pattern = re.compile(rf"{re.escape(name)}.*?(\d{{1,2}}\.\d)\s", re.IGNORECASE | re.DOTALL)
        m = pattern.search(text)
        if m:
            kwh = safe_float(m.group(1))
            if kwh:
                vehicles.append(Vehicle(brand="Tesla", model=name, powertrain="EV", kwh_per_100km=kwh))

    return vehicles

def parse_byd_atto3_wltp() -> Optional[Vehicle]:
    """
    BYD EU page: shows energy consumption WLTP combined as '16 kWh/100km' (example).
    """
    url = "https://www.byd.com/eu/electric-cars/atto3"
    html = fetch_url(url)
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text("\n", strip=True)

    # Look for "kWh/100km" then capture number before it
    m = re.search(r"(\d+(?:\.\d+)?)\s*kWh/100km", text)
    if not m:
        return None

    kwh = safe_float(m.group(1))
    if not kwh:
        return None

    return Vehicle(brand="BYD", model="ATTO 3", powertrain="EV", kwh_per_100km=kwh)

def get_hyundai_ioniq5_from_official_pdf() -> Optional[Vehicle]:
    """
    Hyundai AU official spec sheet PDF includes kWh/100km values.
    Instead of PDF parsing (heavy), we set a conservative default from the published spec range:
    Many trims: 15.58–18.21 kWh/100km. We'll default to 17.0 (typical combined).
    Source: Hyundai AU Specification_Sheet_IONIQ5.pdf
    """
    # If you want true PDF parsing later, we can add pypdf + text extraction.
    return Vehicle(brand="Hyundai", model="IONIQ 5", powertrain="EV", kwh_per_100km=17.0)


# -----------------------------
# Core calculation
# -----------------------------

def compute_costs(
    vehicles: List[Vehicle],
    location_key: str,
    km_per_year: int,
    charging_loss: float,
    custom_elec_rate: float,
    custom_elec_unit: str,
    custom_fuel_price: float,
    custom_fuel_unit: str,
) -> pd.DataFrame:
    """
    Returns a dataframe with:
      - energy/fuel cost per 100km
      - annual cost
      - annual savings vs selected petrol baselines
    """
    rows = []

    # Normalize electricity rate (already in local currency / kWh)
    elec_rate = custom_elec_rate

    # Normalize petrol price to local currency / liter
    if custom_fuel_unit.lower().endswith("/gal"):
        fuel_per_l = custom_fuel_price / 3.785411784
        fuel_unit_norm = custom_fuel_unit.split("/")[0] + "/L"
    else:
        fuel_per_l = custom_fuel_price
        fuel_unit_norm = custom_fuel_unit

    for v in vehicles:
        if v.powertrain == "EV" and v.kwh_per_100km:
            cost_100km = v.kwh_per_100km * elec_rate * charging_loss
            annual_cost = (km_per_year / 100.0) * cost_100km
            rows.append({
                "Brand": v.brand,
                "Model": v.model,
                "Type": "EV",
                "Consumption": f"{v.kwh_per_100km:.2f} kWh/100km",
                "Energy price": f"{elec_rate:.4g} {custom_elec_unit}",
                "Cost / 100km": cost_100km,
                "Annual cost": annual_cost,
                "Currency": custom_elec_unit.split("/")[0],
            })

        if v.powertrain == "ICE" and v.mpg_combined:
            l_per_100km = mpg_to_l_per_100km(v.mpg_combined)
            cost_100km = l_per_100km * fuel_per_l
            annual_cost = (km_per_year / 100.0) * cost_100km
            rows.append({
                "Brand": v.brand,
                "Model": v.model,
                "Type": "Petrol",
                "Consumption": f"{v.mpg_combined:.1f} mpg (~{l_per_100km:.2f} L/100km)",
                "Energy price": f"{fuel_per_l:.4g} {fuel_unit_norm}",
                "Cost / 100km": cost_100km,
                "Annual cost": annual_cost,
                "Currency": fuel_unit_norm.split("/")[0],
            })

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    # Add savings vs cheapest petrol option in the set (customer baseline)
    petrol_df = df[df["Type"] == "Petrol"].copy()
    if not petrol_df.empty:
        baseline = petrol_df["Annual cost"].min()
        df["Annual savings vs best petrol"] = baseline - df["Annual cost"]
    else:
        df["Annual savings vs best petrol"] = None

    # Sort by annual cost
    df = df.sort_values(by="Annual cost", ascending=True).reset_index(drop=True)
    return df


# -----------------------------
# Build default vehicle list
# -----------------------------

def build_default_vehicles() -> List[Vehicle]:
    vehicles: List[Vehicle] = []

    # EVs
    try:
        vehicles += parse_tesla_power_consumption_wltp()
    except Exception:
        # fallback: allow manual edits in UI; keep empty if Tesla scrape fails
        pass

    try:
        byd = parse_byd_atto3_wltp()
        if byd:
            vehicles.append(byd)
    except Exception:
        pass

    # Top EV brand option (Hyundai here)
    vehicles.append(get_hyundai_ioniq5_from_official_pdf())

    # Petrol comparators (customer-like similar class examples)
    vehicles += [
        Vehicle(brand="Toyota", model="Camry (example)", powertrain="ICE", mpg_combined=51.0),
        Vehicle(brand="Mercedes-Benz", model="C 300 (example)", powertrain="ICE", mpg_combined=29.0),
    ]

    # Deduplicate (brand, model)
    seen = set()
    out = []
    for v in vehicles:
        key = (v.brand, v.model, v.powertrain)
        if key not in seen:
            seen.add(key)
            out.append(v)
    return out


# -----------------------------
# Gradio UI
# -----------------------------

def run_compare(location: str, km_per_year: int, charging_loss: float,
                elec_rate: float, elec_unit: str, fuel_price: float, fuel_unit: str) -> Tuple[pd.DataFrame, str]:
    vehicles = build_default_vehicles()
    df = compute_costs(
        vehicles=vehicles,
        location_key=location,
        km_per_year=km_per_year,
        charging_loss=charging_loss,
        custom_elec_rate=elec_rate,
        custom_elec_unit=elec_unit,
        custom_fuel_price=fuel_price,
        custom_fuel_unit=fuel_unit,
    )

    notes = (
        "Notes:\n"
        "- EV costs assume home-charging electricity rate + charging losses.\n"
        "- Petrol costs use mpg->L/100km conversion and your local fuel price.\n"
        "- Some specs are scraped; if a site changes layout, adjust consumption values manually.\n"
    )
    return df, notes


def build_app() -> gr.Blocks:
    with gr.Blocks(title="EV vs Petrol Cost Comparison") as demo:
        gr.Markdown("# EV vs Petrol Cost Comparison (US, Canada, London, Lagos)")
        gr.Markdown("Compare EV energy cost vs petrol cost from a customer perspective (cost per 100km + annual bill).")

        loc_choices = list(DEFAULT_ELECTRICITY_RATES.keys())

        with gr.Row():
            location = gr.Dropdown(loc_choices, value=loc_choices[0], label="Location (preset high/benchmark tariff)")
            km_per_year = gr.Number(value=DEFAULT_KM_PER_YEAR, label="Km per year", precision=0)
            charging_loss = gr.Slider(1.00, 1.25, value=DEFAULT_CHARGING_LOSS, step=0.01, label="Charging loss factor")

        # Pre-fill rate fields based on location choice
        elec_rate = gr.Number(value=DEFAULT_ELECTRICITY_RATES[loc_choices[0]]["value"], label="Electricity rate (editable)")
        elec_unit = gr.Textbox(value=DEFAULT_ELECTRICITY_RATES[loc_choices[0]]["unit"], label="Electricity unit")

        fuel_price = gr.Number(value=DEFAULT_FUEL_PRICES["US (Regular)"]["value"], label="Fuel price (editable)")
        fuel_unit = gr.Textbox(value=DEFAULT_FUEL_PRICES["US (Regular)"]["unit"], label="Fuel unit")

        def on_location_change(loc: str):
            e = DEFAULT_ELECTRICITY_RATES[loc]
            # map fuel default by region
            if loc.startswith("US"):
                f = DEFAULT_FUEL_PRICES["US (Regular)"]
            elif loc.startswith("Canada"):
                f = DEFAULT_FUEL_PRICES["Canada (Regular)"]
            elif "UK" in loc or "London" in loc:
                f = DEFAULT_FUEL_PRICES["London, UK (Petrol)"]
            else:
                f = DEFAULT_FUEL_PRICES["Lagos, Nigeria (PMS)"]

            return e["value"], e["unit"], f["value"], f["unit"]

        location.change(
            on_location_change,
            inputs=[location],
            outputs=[elec_rate, elec_unit, fuel_price, fuel_unit],
        )

        btn = gr.Button("Run comparison")
        out_table = gr.Dataframe(label="Results", interactive=False, wrap=True)
        out_notes = gr.Textbox(label="Notes", lines=6)

        btn.click(
            run_compare,
            inputs=[location, km_per_year, charging_loss, elec_rate, elec_unit, fuel_price, fuel_unit],
            outputs=[out_table, out_notes],
        )

        gr.Markdown("### Tip\nIf you want exact trims or real-world efficiency, add a manual override section (easy to extend).")

    return demo


if __name__ == "__main__":
    app = build_app()
    app.launch(server_name="0.0.0.0", server_port=7860)
