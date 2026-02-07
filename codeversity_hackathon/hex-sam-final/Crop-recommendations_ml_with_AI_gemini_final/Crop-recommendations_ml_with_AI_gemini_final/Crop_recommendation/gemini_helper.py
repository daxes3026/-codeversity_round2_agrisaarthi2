import google.generativeai as genai
import os
import hashlib
import json

# ================= GEMINI CONFIG =================
genai.configure(api_key=os.getenv("AIzaSyCZRW0UA1EWbSRzAbIzpi62c4k8kIB1H1E"))

# ================= CACHE SETUP =================
DATA_DIR = "data"
CACHE_FILE = os.path.join(DATA_DIR, "gemini_cache.json")

os.makedirs(DATA_DIR, exist_ok=True)

# Load cache
if os.path.exists(CACHE_FILE):
    with open(CACHE_FILE, "r") as f:
        CACHE = json.load(f)
else:
    CACHE = {}

# ================= CACHE KEY =================
def get_cache_key(crop, values):
    key_str = crop + json.dumps(values, sort_keys=True)
    return hashlib.md5(key_str.encode()).hexdigest()

# ================= MAIN FUNCTION =================
def get_crop_explanation(crop, values):
    cache_key = get_cache_key(crop, values)

    # ✅ Return cached response if available
    if cache_key in CACHE:
        return CACHE[cache_key]

    prompt = f"""
You are an agriculture advisor for Indian farmers.

Crop: {crop}

Conditions:
N={values['Nitrogen']}, P={values['Phosporus']}, K={values['Potassium']},
Temp={values['Temperature']}°C, Humidity={values['Humidity']}%,
pH={values['pH']}, Rainfall={values['Rainfall']} mm

Respond in the EXACT format below.
Keep total response under 120 words.
Do NOT add extra headings or tables.

FORMAT:
Why suitable:
- (max 2 bullets)

Water:
- (1 short line)

Fertilizer:
- (1 short line)

Disease alert:
- (1 short line)

Harvest:
- (1 short line)
"""

    try:
        model = genai.GenerativeModel("models/gemini-1.5-flash")
        response = model.generate_content(prompt)
        text = response.text.strip()

    except Exception:
        # ✅ Clean bullet-style fallback (UI-friendly)
        text = (
            "Why suitable:\n"
            "- Crop matches soil nutrient and climate conditions\n\n"
            "Water:\n"
            "- Maintain regular irrigation based on soil moisture\n\n"
            "Fertilizer:\n"
            "- Use balanced NPK fertilizer as per crop stage\n\n"
            "Disease alert:\n"
            "- Monitor leaves for early pest or fungal signs\n\n"
            "Harvest:\n"
            "- Harvest at full maturity for best yield"
        )

    # Save to cache
    CACHE[cache_key] = text
    with open(CACHE_FILE, "w") as f:
        json.dump(CACHE, f, indent=2)

    return text
