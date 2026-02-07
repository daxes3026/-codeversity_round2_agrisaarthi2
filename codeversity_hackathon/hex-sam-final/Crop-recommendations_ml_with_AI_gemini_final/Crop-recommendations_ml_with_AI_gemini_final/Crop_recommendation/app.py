from flask import Flask, render_template, request, jsonify
import numpy as np
import pickle
import json
import os
import pandas as pd

from calculation import calculate_profit
from gemini_helper import get_crop_explanation

# ======================================================
# CONFIG & MANUAL OVERRIDES
# ======================================================
USE_MANUAL_PH = True
MANUAL_PH_VALUE = 6.3

app = Flask(__name__)

# ================= PATHS =================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
CROP_DATA = pd.read_csv(os.path.join(DATA_DIR, "crop_yield.csv"))

UI_JSON = os.path.join(DATA_DIR, "ui_data.json")
SENSOR_JSON = os.path.join(DATA_DIR, "sensor_data.json")
FINAL_JSON = os.path.join(DATA_DIR, "unified_input.json")

os.makedirs(DATA_DIR, exist_ok=True)

# ================= LOAD ML MODELS =================
model = pickle.load(open(os.path.join(BASE_DIR, "model.pkl"), "rb"))
sc = pickle.load(open(os.path.join(BASE_DIR, "standscaler.pkl"), "rb"))
mx = pickle.load(open(os.path.join(BASE_DIR, "minmaxscaler.pkl"), "rb"))

# ================= SCHEME DATABASE =================
SCHEME_DB = {
    "PM-KISAN": {
        "name": "Pradhan Mantri Kisan Samman Nidhi (PM-KISAN)",
        "theme": "Income Support: ₹6000/year for landholding farmers",
        "supporting": "100% Direct Benefit Transfer (DBT)",
        "docs": "Aadhaar; Bank Passbook; Land Records (RoR)",
        "where": "Online (PM-KISAN Portal) / CSCs",
        "link": "https://pmkisan.gov.in/"
    },
    "KCC": {
        "name": "Kisan Credit Card (KCC)",
        "theme": "Credit Limit up to ₹5 Lakh @ 4% effective interest",
        "supporting": "Interest Subvention: 3% for prompt repayment",
        "docs": "Land Documents; Aadhaar; PAN Card",
        "where": "Bank Branch / Online",
        "link": "https://pmkisan.gov.in/Kcc/"
    },
    "PMFBY": {
        "name": "Pradhan Mantri Fasal Bima Yojana (PMFBY)",
        "theme": "Crop Insurance against weather/pest failure",
        "supporting": "Govt pays balance premium over farmer share",
        "docs": "Sowing Certificate; LPC; Aadhaar",
        "where": "National Crop Insurance Portal / Banks",
        "link": "https://pmfby.gov.in/"
    },
    "PM-KUSUM": {
        "name": "PM-KUSUM (Solar Pumps)",
        "theme": "60% Subsidy for Solar Pumps (Small Farmers Priority)",
        "supporting": "Central + State Subsidy (30% + 30%)",
        "docs": "Land ownership proof; Aadhaar; Bank details",
        "where": "State Renewable Energy Portals",
        "link": "https://mnre.gov.in/solar/schemes/pm-kusum/"
    },
    "AIF": {
        "name": "Agriculture Infrastructure Fund (AIF)",
        "theme": "Interest Subvention: 3% p.a. on loans for Post-Harvest Infra",
        "supporting": "Credit Guarantee coverage",
        "docs": "DPR; KYC; Land details",
        "where": "AIF Portal",
        "link": "https://agriinfra.dac.gov.in/"
    },
    "iKhedut": {
        "name": "Gujarat Tractor Subsidy (iKhedut)",
        "theme": "Financial Assistance for Tractor Purchase",
        "supporting": "Small/Marginal: 50% Subsidy | General: 40%",
        "docs": "7/12 Land extracts; Aadhaar; Caste Cert.",
        "where": "iKhedut Portal",
        "link": "https://ikhedut.gujarat.gov.in/"
    }
}

# ================= CROP -> SCHEME MAPPING =================
CROP_SCHEME_MAP = {
    # Risky Crops -> Insurance
    "Rice": "PMFBY", "Cotton": "PMFBY", "Jute": "PMFBY", "Mothbeans": "PMFBY",
    
    # Input Heavy -> Credit
    "Maize": "KCC", "Lentil": "KCC", "Blackgram": "KCC", "Mungbean": "KCC", 
    "Chickpea": "KCC", "Pigeonpeas": "KCC", "Kidneybeans": "KCC",
    
    # High Value -> Infra
    "Apple": "AIF", "Orange": "AIF", "Grapes": "AIF", "Banana": "AIF", 
    "Mango": "AIF", "Papaya": "AIF", "Coconut": "AIF", "Coffee": "AIF",
    
    # Water Heavy -> Solar Pumps
    "Watermelon": "PM-KUSUM", "Muskmelon": "PM-KUSUM", "Pomegranate": "PM-KUSUM"
}

# ================= DEFAULT SENSOR SETUP =================
if not os.path.exists(SENSOR_JSON):
    with open(SENSOR_JSON, "w") as f:
        json.dump({"Temperature": 0, "Humidity": 0, "pH": MANUAL_PH_VALUE}, f, indent=4)

# ================= ROUTES =================
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/sensor", methods=["POST"])
def receive_sensor():
    try:
        data = request.get_json(force=True)
        sensor_data = {
            "Temperature": float(data["Temperature"]),
            "Humidity": float(data["Humidity"]),
            "pH": MANUAL_PH_VALUE if USE_MANUAL_PH else float(data["pH"])
        }
        with open(SENSOR_JSON, "w") as f:
            json.dump(sensor_data, f, indent=4)
        return jsonify({"status": "saved"}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/predict", methods=["POST"])
def predict():
    # Capture Crop Inputs + NEW Scheme Eligibility Inputs
    ui_data = {
        "Nitrogen": float(request.form["Nitrogen"]),
        "Phosporus": float(request.form["Phosporus"]),
        "Potassium": float(request.form["Potassium"]),
        "Rainfall": float(request.form["Rainfall"]),
        "LandSize": float(request.form["LandSize"]),  # New Input
        "Income": float(request.form["Income"])       # New Input
    }

    with open(UI_JSON, "w") as f:
        json.dump(ui_data, f, indent=4)

    return run_pipeline()

def run_pipeline():
    with open(UI_JSON, "r") as f:
        ui = json.load(f)
    with open(SENSOR_JSON, "r") as f:
        sensor = json.load(f)

    # Prepare data for Model (Only ML features)
    model_input = {
        "Nitrogen": ui["Nitrogen"], "Phosporus": ui["Phosporus"], "Potassium": ui["Potassium"],
        "Temperature": sensor["Temperature"], "Humidity": sensor["Humidity"],
        "pH": sensor["pH"], "Rainfall": ui["Rainfall"]
    }
    
    with open(FINAL_JSON, "w") as f:
        json.dump(model_input, f, indent=4) # Save model input separately if needed

    # 1. Predict Crop
    crop = predict_crop(model_input)
    explanation = get_crop_explanation(crop, model_input)
    
    # 2. Determine Scheme based on Crop AND User Profile
    land_size = ui["LandSize"] # in Hectares
    income = ui["Income"]
    
    # Eligibility Check Logic
    is_small_farmer = land_size <= 2.0  # Definition: <= 2 Hectares
    
    scheme_key = CROP_SCHEME_MAP.get(crop, "PM-KISAN")
    scheme_details = SCHEME_DB.get(scheme_key).copy() # Copy to avoid modifying DB

    # Customizing the display based on eligibility
    if is_small_farmer:
        scheme_details["eligibility_msg"] = "✅ Eligible for Small Farmer Benefits"
        if scheme_key == "iKhedut":
            scheme_details["supporting"] = "Small/Marginal Farmer Rate: 50% Subsidy"
        elif scheme_key == "PM-KUSUM":
            scheme_details["supporting"] = "Priority Allocation for Small Farmers (60% Subsidy)"
    else:
        scheme_details["eligibility_msg"] = "ℹ️ General Category Eligibility"
        if scheme_key == "iKhedut":
            scheme_details["supporting"] = "General Farmer Rate: 40% Subsidy"

    # Pass 'land_size' to template so we can pre-fill the Profit Page
    return render_template(
        "index.html",
        result=crop,
        values=model_input,
        explanation=explanation,
        scheme=scheme_details,
        user_land_size=land_size 
    )

@app.route("/profit-page")
def profit_page():
    crop = request.args.get("crop")
    # Auto-fill land size if passed from index
    land_size = request.args.get("land_size", "") 
    return render_template("profit.html", crop=crop, saved_land_size=land_size)

@app.route("/profit", methods=["POST"])
def profit():
    crop = request.form["crop"]
    land_size = float(request.form["land_size"])
    market_price = float(request.form["market_price"])
    fertilizer_cost = float(request.form["fertilizer_cost"])
    electricity_cost = float(request.form["electricity_cost"])
    labour_cost = float(request.form["labour_cost"])
    misc_cost = float(request.form["misc_cost"])

    crop_row = CROP_DATA[CROP_DATA["crop"].str.strip().str.lower() == crop.lower()].iloc[0]

    total_yield, revenue, total_cost, net_profit = calculate_profit(
        land_size, crop_row["yield_per_m2"], market_price,
        fertilizer_cost, electricity_cost, labour_cost, misc_cost
    )

    return render_template("profit.html", crop=crop, total_yield=round(total_yield, 2),
                           revenue=round(revenue, 2), total_cost=round(total_cost, 2),
                           net_profit=round(net_profit, 2), saved_land_size=land_size)

def predict_crop(data):
    features = np.array([[ 
        data["Nitrogen"], data["Phosporus"], data["Potassium"],
        data["Temperature"], data["Humidity"], data["pH"], data["Rainfall"]
    ]])
    features = mx.transform(features)
    features = sc.transform(features)
    pred = model.predict(features)[0]
    
    crops = {
        1: "Rice", 2: "Maize", 3: "Jute", 4: "Cotton", 5: "Coconut", 6: "Papaya",
        7: "Orange", 8: "Apple", 9: "Muskmelon", 10: "Watermelon", 11: "Grapes",
        12: "Mango", 13: "Banana", 14: "Pomegranate", 15: "Lentil", 16: "Blackgram",
        17: "Mungbean", 18: "Mothbeans", 19: "Pigeonpeas", 20: "Kidneybeans",
        21: "Chickpea", 22: "Coffee"
    }
    return crops.get(pred, "Unknown")

if __name__ == "__main__":
    app.run(debug=True)