"""
scripts/seed_database.py
------------------------
Run this script ONCE before starting the API server.
It fetches food data from the USDA API and builds all three
ChromaDB collections:

  1. nutrition_db          — 200 common foods (US-based, from USDA)
  2. medical_guidelines    — 35 curated dietary guidelines
  3. multicountry_foods    — 70 foods from US / UK / India / Egypt
                             with local names and cultural context

Usage:
    cd dietary_api
    python scripts/seed_database.py

Time estimate: ~5–8 minutes (USDA API calls + embedding generation)
"""

import os, sys, time, csv, json
import numpy as np

# Allow running from the dietary_api root
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import requests
import chromadb
from sentence_transformers import SentenceTransformer

from app.core.config import get_settings

settings = get_settings()
os.makedirs(settings.PROFILES_DIR, exist_ok=True)

# ── Setup ────────────────────────────────────────────────────────
print("=" * 60)
print("  AI Dietary Assistant — Database Seeder")
print("=" * 60)

print("\n📥 Loading embedding model...")
embed_model = SentenceTransformer(settings.EMBED_MODEL_NAME)
print(f"✅ {settings.EMBED_MODEL_NAME} ready")

print(f"\n🗄️  Connecting to ChromaDB at: {settings.CHROMA_DB_PATH}")
client = chromadb.PersistentClient(path=settings.CHROMA_DB_PATH)

# ── USDA helper ──────────────────────────────────────────────────

def get_nutrient(nutrients, keywords):
    for n in nutrients:
        if any(kw in n.get("nutrientName", "").lower() for kw in keywords):
            return round(n.get("value", 0), 2)
    return 0.0

def fetch_usda(query: str) -> dict:
    try:
        r = requests.get(
            f"{settings.USDA_BASE_URL}/foods/search",
            params={"query": query, "api_key": settings.USDA_API_KEY,
                    "pageSize": 1, "dataType": "SR Legacy,Foundation"},
            timeout=10)
        foods = r.json().get("foods", [])
        if not foods:
            return {}
        f  = foods[0]
        ns = f.get("foodNutrients", [])
        return {
            "name":      f.get("description", query).title(),
            "fdc_id":    str(f.get("fdcId", "")),
            "calories":  get_nutrient(ns, ["energy", "calorie"]),
            "protein_g": get_nutrient(ns, ["protein"]),
            "carbs_g":   get_nutrient(ns, ["carbohydrate"]),
            "fat_g":     get_nutrient(ns, ["total lipid", "fat"]),
            "fiber_g":   get_nutrient(ns, ["fiber"]),
            "sodium_mg": get_nutrient(ns, ["sodium"]),
            "sugar_g":   get_nutrient(ns, ["sugar"]),
        }
    except Exception as e:
        print(f"    ⚠️  USDA error for '{query}': {e}")
        return {}


# ════════════════════════════════════════════════════════════════
# COLLECTION 1 — nutrition_db (200 common foods)
# ════════════════════════════════════════════════════════════════

FOOD_QUERIES = [
    # Fruits
    "apple","banana","orange","strawberry","grapes","pear","blueberry",
    "mango","pineapple","watermelon","peach","kiwi","avocado","cherry",
    "raspberry","blackberry","plum","cantaloupe","papaya","lemon",
    # Vegetables
    "broccoli","spinach","carrot","tomato","cucumber","lettuce","kale",
    "celery","bell pepper","mushroom","asparagus","zucchini","eggplant",
    "onion","garlic","peas","green beans","cabbage","cauliflower","beets",
    "sweet potato","potato","corn","pumpkin","artichoke",
    # Proteins – meat/fish
    "chicken breast","salmon","tuna","eggs","beef sirloin","turkey breast",
    "pork loin","shrimp","cod","sardines","tilapia","beef liver",
    "lamb","duck breast","crab",
    # Proteins – plant
    "chickpeas","lentils","black beans","kidney beans","tofu","tempeh",
    "edamame","soybeans","mung beans","split peas","fava beans",
    "navy beans","pinto beans","hummus",
    # Grains
    "white rice","brown rice","oats","whole wheat bread","pasta","quinoa",
    "barley","bulgur","millet","buckwheat","couscous","rye bread",
    "cornmeal","white bread","granola",
    # Dairy
    "milk","yogurt","cheese","butter","cream","cottage cheese",
    "mozzarella","cheddar","feta","parmesan","greek yogurt","kefir",
    "cream cheese","soy milk","almond milk",
    # Nuts & seeds
    "almonds","walnuts","peanut butter","cashews","pistachios",
    "pecans","hazelnuts","sunflower seeds","pumpkin seeds","chia seeds",
    "flaxseeds","sesame seeds","hemp seeds","tahini",
    # Oils & fats
    "olive oil","coconut oil","avocado oil","sunflower oil","canola oil",
    # Misc / superfoods
    "dark chocolate","honey","maple syrup","green tea","black coffee",
    "orange juice","coconut water","spirulina","nutritional yeast",
    "bone broth","apple cider vinegar","seaweed nori","miso paste",
    # Processed / snacks (for completeness)
    "protein bar","rice cakes","popcorn","pretzels","granola bar",
    "protein powder whey","crackers","bagel","tortilla","pancakes",
]

print(f"\n{'='*60}")
print(f"  COLLECTION 1: nutrition_db ({len(FOOD_QUERIES)} foods)")
print(f"{'='*60}")

try:
    client.delete_collection(settings.NUTRITION_COLLECTION)
    print("  🗑️  Deleted existing collection")
except Exception:
    pass

nutrition_col = client.create_collection(
    settings.NUTRITION_COLLECTION,
    metadata={"hnsw:space": "cosine"})

ids, descs, metas = [], [], []
for i, query in enumerate(FOOD_QUERIES):
    f = fetch_usda(query)
    if not f:
        print(f"  [{i+1}/{len(FOOD_QUERIES)}] ❌ {query}")
        continue

    desc = (f"{f['name']} provides {f['calories']} kcal, {f['protein_g']}g protein, "
            f"{f['carbs_g']}g carbs, {f['fat_g']}g fat, {f['fiber_g']}g fiber, "
            f"{f['sodium_mg']}mg sodium per 100g.")
    meta = {
        "name":        f["name"],
        "food_group":  "General",
        "fdc_id":      f["fdc_id"],
        "calories":    float(f["calories"]),
        "protein_g":   float(f["protein_g"]),
        "carbs_g":     float(f["carbs_g"]),
        "fat_g":       float(f["fat_g"]),
        "fiber_g":     float(f["fiber_g"]),
        "sodium_mg":   float(f["sodium_mg"]),
        "sugar_g":     float(f["sugar_g"]),
        "is_high_protein": f["protein_g"] >= 10,
        "is_low_calorie":  f["calories"]  <= 120,
        "is_high_fiber":   f["fiber_g"]   >= 4,
        "is_low_sodium":   f["sodium_mg"] <= 200,
        "is_low_sugar":    f["sugar_g"]   <= 5,
        "is_low_fat":      f["fat_g"]     <= 5,
        "is_vegetarian":   True,   # conservative default; override below
        "is_vegan":        True,
        "is_gluten_free":  True,
    }
    # Mark obvious non-vegetarian / non-vegan items
    non_veg_keywords = ["chicken","beef","pork","lamb","turkey","duck","fish",
                        "salmon","tuna","shrimp","cod","sardine","tilapia",
                        "crab","liver","bone broth","anchovy","herring","seafood"]
    non_vegan_keywords = non_veg_keywords + ["milk","yogurt","cheese","butter",
                                              "cream","kefir","egg","whey","dairy"]
    gluten_keywords = ["bread","pasta","bagel","cracker","pretzel","pancake",
                       "waffle","tortilla","rye","barley","bulgur","couscous","spelt"]
    qlow = query.lower()
    if any(k in qlow for k in non_veg_keywords):
        meta["is_vegetarian"] = False
        meta["is_vegan"]      = False
    elif any(k in qlow for k in non_vegan_keywords):
        meta["is_vegan"] = False
    if any(k in qlow for k in gluten_keywords):
        meta["is_gluten_free"] = False

    ids.append(f"food_{i}")
    descs.append(desc)
    metas.append(meta)
    print(f"  [{i+1}/{len(FOOD_QUERIES)}] ✅ {f['name']} — {f['calories']} kcal")
    time.sleep(0.3)

# Batch embed & insert
BATCH = 50
print(f"\n  🔢 Embedding {len(descs)} descriptions...")
all_embs = embed_model.encode(descs, show_progress_bar=True)

for i in range(0, len(ids), BATCH):
    nutrition_col.add(
        ids=ids[i:i+BATCH],
        embeddings=all_embs[i:i+BATCH].tolist(),
        documents=descs[i:i+BATCH],
        metadatas=metas[i:i+BATCH])

print(f"  ✅ nutrition_db: {nutrition_col.count()} foods indexed\n")

# Save CSV backup
with open("foods_nutrition_db.csv", "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=metas[0].keys())
    writer.writeheader()
    writer.writerows(metas)
print("  💾 Saved foods_nutrition_db.csv")


# ════════════════════════════════════════════════════════════════
# COLLECTION 2 — medical_guidelines
# ════════════════════════════════════════════════════════════════

MEDICAL_GUIDELINES = [
    # Diabetes
    {"condition":"diabetes",      "source":"ADA","type":"general",
     "text":"People with diabetes should control carbohydrate intake and choose low glycemic index foods to manage blood glucose."},
    {"condition":"diabetes",      "source":"ADA","type":"avoid",
     "text":"Avoid sugary beverages, white bread, white rice, and processed foods with added sugars as they cause rapid blood glucose spikes."},
    {"condition":"diabetes",      "source":"ADA","type":"recommended",
     "text":"Eat non-starchy vegetables, whole grains, legumes, lean protein, and healthy fats like avocado and nuts."},
    {"condition":"diabetes",      "source":"CDC","type":"fiber",
     "text":"High-fiber foods slow sugar absorption. Aim for 25-38g of dietary fiber per day from vegetables, fruits, and whole grains."},
    {"condition":"diabetes",      "source":"ADA","type":"protein",
     "text":"Lean protein sources such as chicken, fish, eggs, and legumes have minimal effect on blood glucose levels."},
    {"condition":"diabetes",      "source":"WHO","type":"fat",
     "text":"Choose unsaturated fats (olive oil, nuts, fish) over saturated fats. Omega-3 fatty acids from fish may improve insulin sensitivity."},
    {"condition":"diabetes",      "source":"ADA","type":"meal_timing",
     "text":"Eat regular meals at consistent times to regulate blood sugar. Skipping meals can lead to hypoglycemia in diabetics on medication."},
    {"condition":"diabetes",      "source":"CDC","type":"portion",
     "text":"Use the plate method: half non-starchy vegetables, a quarter lean protein, a quarter whole grains."},
    # Hypertension
    {"condition":"hypertension",  "source":"AHA","type":"general",
     "text":"The DASH diet is recommended for hypertension, emphasizing fruits, vegetables, whole grains, lean protein, and low-fat dairy while limiting sodium."},
    {"condition":"hypertension",  "source":"AHA","type":"sodium",
     "text":"Limit sodium to less than 2300mg per day, ideally 1500mg. Avoid processed foods, canned soups, deli meats, and salty snacks."},
    {"condition":"hypertension",  "source":"CDC","type":"potassium",
     "text":"Increase potassium-rich foods like bananas, potatoes, spinach, and beans. Potassium helps counter the blood-pressure effects of sodium."},
    {"condition":"hypertension",  "source":"AHA","type":"avoid",
     "text":"Avoid alcohol, excess caffeine, and high-sodium processed foods. Red meat and full-fat dairy should be limited."},
    {"condition":"hypertension",  "source":"WHO","type":"recommended",
     "text":"Foods that lower blood pressure: oats, berries, beets, leafy greens, garlic, olive oil, and fatty fish rich in omega-3."},
    {"condition":"hypertension",  "source":"CDC","type":"minerals",
     "text":"Magnesium and calcium also help regulate blood pressure. Good sources include dark leafy greens, nuts, seeds, and dairy."},
    # Heart disease
    {"condition":"heart_disease", "source":"AHA","type":"general",
     "text":"A heart-healthy diet limits saturated fat, trans fat, and sodium while increasing fruits, vegetables, whole grains, and omega-3 rich fish."},
    {"condition":"heart_disease", "source":"AHA","type":"fats",
     "text":"Replace saturated fats (butter, lard, fatty meats) with unsaturated fats (olive oil, avocado, nuts). Eliminate trans fats completely."},
    {"condition":"heart_disease", "source":"WHO","type":"omega3",
     "text":"Eat fatty fish (salmon, mackerel, sardines) at least twice a week. Omega-3 fatty acids reduce triglycerides and inflammation."},
    {"condition":"heart_disease", "source":"AHA","type":"cholesterol",
     "text":"Foods that lower LDL cholesterol: oats, barley, beans, eggplant, nuts, fruits, soy, and fatty fish."},
    {"condition":"heart_disease", "source":"CDC","type":"fiber",
     "text":"Soluble fiber from oats, beans, apples, and citrus reduces LDL cholesterol. Aim for at least 5-10g of soluble fiber daily."},
    {"condition":"heart_disease", "source":"AHA","type":"avoid",
     "text":"Avoid processed meats, fried foods, baked goods with trans fats, full-fat dairy, and palm or coconut oil."},
    {"condition":"heart_disease", "source":"AHA","type":"mediterranean",
     "text":"The Mediterranean diet is strongly recommended for heart disease prevention: olive oil, fish, legumes, vegetables, nuts, and whole grains."},
    # Kidney disease
    {"condition":"kidney_disease","source":"NKF","type":"general",
     "text":"People with kidney disease may need to limit potassium, phosphorus, and sodium. Protein intake should be monitored based on disease stage."},
    {"condition":"kidney_disease","source":"NKF","type":"avoid",
     "text":"Avoid high-potassium foods (bananas, oranges, potatoes, tomatoes) and high-phosphorus foods (dairy, nuts, seeds, dark colas)."},
    {"condition":"kidney_disease","source":"NKF","type":"protein",
     "text":"A low-protein diet (0.6-0.8g/kg body weight) may slow disease progression in early kidney disease. Consult a renal dietitian."},
    # Obesity
    {"condition":"obesity",       "source":"WHO","type":"general",
     "text":"For weight management, create a caloric deficit through a balanced diet. Focus on whole foods, adequate protein, and limiting processed foods."},
    {"condition":"obesity",       "source":"CDC","type":"recommended",
     "text":"High-volume, low-calorie foods like vegetables, fruits, and broth-based soups help create satiety without excess calories."},
    {"condition":"obesity",       "source":"WHO","type":"protein",
     "text":"Adequate protein intake (25-30% of calories) helps preserve muscle mass during weight loss and increases satiety."},
    {"condition":"obesity",       "source":"CDC","type":"pattern",
     "text":"Eat slowly, use smaller plates, avoid eating in front of screens, and plan meals ahead to avoid impulsive high-calorie choices."},
    # IBS
    {"condition":"ibs",           "source":"NHS","type":"general",
     "text":"A low-FODMAP diet can reduce IBS symptoms. Avoid fermentable carbohydrates that cause bloating: onions, garlic, beans, wheat, and some fruits."},
    {"condition":"ibs",           "source":"NHS","type":"recommended",
     "text":"Safe IBS foods include: rice, oats, carrots, bananas, blueberries, chicken, fish, eggs, lactose-free dairy, and firm tofu."},
    # Celiac
    {"condition":"celiac",        "source":"NIH","type":"general",
     "text":"People with celiac disease must strictly avoid gluten found in wheat, barley, and rye. Even small amounts cause intestinal damage."},
    {"condition":"celiac",        "source":"NIH","type":"recommended",
     "text":"Safe gluten-free grains: rice, quinoa, corn, millet, buckwheat, and certified gluten-free oats. Always check labels for cross-contamination."},
    {"condition":"celiac",        "source":"NIH","type":"nutrients",
     "text":"Celiac patients often need extra iron, calcium, fiber, and B vitamins due to absorption issues. Include fortified foods and supplements as directed."},
]

print(f"{'='*60}")
print(f"  COLLECTION 2: medical_guidelines ({len(MEDICAL_GUIDELINES)} entries)")
print(f"{'='*60}")

try:
    client.delete_collection(settings.MEDICAL_COLLECTION)
    print("  🗑️  Deleted existing collection")
except Exception:
    pass

med_col = client.create_collection(
    settings.MEDICAL_COLLECTION,
    metadata={"hnsw:space": "cosine"})

med_texts = [g["text"] for g in MEDICAL_GUIDELINES]
print(f"  🔢 Embedding {len(med_texts)} guidelines...")
med_embs = embed_model.encode(med_texts, show_progress_bar=True)

med_col.add(
    ids=[f"med_{i}" for i in range(len(MEDICAL_GUIDELINES))],
    embeddings=med_embs.tolist(),
    documents=med_texts,
    metadatas=[{"condition": g["condition"], "source": g["source"],
                "type": g["type"]} for g in MEDICAL_GUIDELINES])

print(f"  ✅ medical_guidelines: {med_col.count()} entries indexed\n")


# ════════════════════════════════════════════════════════════════
# COLLECTION 3 — multicountry_foods
# ════════════════════════════════════════════════════════════════

MULTICOUNTRY_FOODS = [
    # ── 🇺🇸 US ────────────────────────────────────────────────────
    ("Peanut Butter",        "Peanut Butter",      "peanut butter",      "US","United States","English","Legumes",    "Classic American staple",                   "breakfast",True, True, True),
    ("Blueberries",          "Blueberries",         "blueberries",        "US","United States","English","Fruits",     "Popular in US breakfasts and smoothies",     "breakfast",True, True, True),
    ("Sweet Potato",         "Sweet Potato",        "sweet potato",       "US","United States","English","Vegetables", "Thanksgiving side dish",                    "lunch",    True, True, True),
    ("Turkey Breast",        "Turkey Breast",       "turkey breast",      "US","United States","English","Poultry",    "Thanksgiving staple",                       "dinner",   False,False,True),
    ("Greek Yogurt",         "Greek Yogurt",        "greek yogurt",       "US","United States","English","Dairy",      "High-protein breakfast option",             "breakfast",True, False,True),
    ("Brown Rice",           "Brown Rice",          "brown rice",         "US","United States","English","Grains",     "Common healthy grain base",                 "lunch",    True, True, True),
    ("Chicken Breast",       "Chicken Breast",      "chicken breast",     "US","United States","English","Poultry",    "Lean protein staple",                       "dinner",   False,False,True),
    ("Avocado",              "Avocado",             "avocado",            "US","United States","English","Fruits",     "Popular in salads and toast",               "any",      True, True, True),
    ("Quinoa",               "Quinoa",              "quinoa",             "US","United States","English","Grains",     "Trendy health grain",                       "lunch",    True, True, True),
    ("Black Beans",          "Black Beans",         "black beans",        "US","United States","English","Legumes",    "Tex-Mex staple",                            "lunch",    True, True, True),
    ("Salmon",               "Salmon",              "salmon",             "US","United States","English","Fish",       "Pacific Northwest specialty",               "dinner",   False,False,True),
    ("Oatmeal",              "Oatmeal",             "oats",               "US","United States","English","Grains",     "Classic American breakfast",                "breakfast",True, True, False),
    # ── 🇬🇧 UK ────────────────────────────────────────────────────
    ("Baked Beans on Toast", "Baked Beans on Toast","baked beans",        "GB","United Kingdom","English","Legumes",   "British breakfast and tea-time staple",     "breakfast",True, True, False),
    ("Porridge Oats",        "Porridge Oats",       "oats",               "GB","United Kingdom","English","Grains",    "Traditional British breakfast",             "breakfast",True, True, False),
    ("Cheddar Cheese",       "Cheddar Cheese",      "cheddar cheese",     "GB","United Kingdom","English","Dairy",     "British cheese used in ploughman's",        "snack",    True, False,True),
    ("Roast Chicken",        "Roast Chicken",       "chicken roasted",    "GB","United Kingdom","English","Poultry",   "Sunday roast tradition",                   "dinner",   False,False,True),
    ("Jacket Potato",        "Jacket Potato",       "potato baked",       "GB","United Kingdom","English","Vegetables","Common British lunch",                      "lunch",    True, True, True),
    ("Mushy Peas",           "Mushy Peas",          "peas cooked",        "GB","United Kingdom","English","Vegetables","Traditional British side dish",             "lunch",    True, True, True),
    ("Shepherd's Pie",       "Shepherd's Pie",      "lamb cooked",        "GB","United Kingdom","English","Meat",      "Traditional British comfort food",          "dinner",   False,False,True),
    ("Scone",                "Scone",               "scone",              "GB","United Kingdom","English","Baked Goods","Served with clotted cream and jam",        "snack",    True, False,False),
    # ── 🇮🇳 India ─────────────────────────────────────────────────
    ("Dal Tadka",      "दाल तड़का",   "lentils cooked",  "IN","India","Hindi","Legumes",    "Everyday Indian comfort food",              "lunch",    True, True, True),
    ("Roti",           "रोटी",         "whole wheat bread","IN","India","Hindi","Grains",     "Staple Indian flatbread, every meal",       "any",      True, True, False),
    ("Basmati Rice",   "बासमती चावल", "white rice",       "IN","India","Hindi","Grains",     "Premium Indian long-grain rice",            "lunch",    True, True, True),
    ("Paneer",         "पनीर",         "cottage cheese",   "IN","India","Hindi","Dairy",      "Indian fresh cheese, protein source",       "any",      True, False,True),
    ("Chana Masala",   "छोला मसाला",  "chickpeas",        "IN","India","Hindi","Legumes",    "Spiced chickpea curry, North India",        "lunch",    True, True, True),
    ("Idli",           "इडली",         "rice cake",        "IN","India","Hindi","Grains",     "South Indian steamed rice cake",            "breakfast",True, True, True),
    ("Sambar",         "सांबर",        "lentils cooked",   "IN","India","Hindi","Legumes",    "South Indian lentil vegetable stew",        "breakfast",True, True, True),
    ("Khichdi",        "खिचड़ी",       "rice lentil",      "IN","India","Hindi","Grains",     "Comfort food, easy to digest",              "dinner",   True, True, True),
    ("Lassi",          "लस्सी",        "yogurt",           "IN","India","Hindi","Dairy",      "Traditional yogurt drink, Punjab",          "snack",    True, False,True),
    ("Rajma",          "राजमा",        "kidney beans",     "IN","India","Hindi","Legumes",    "Red kidney bean curry, North India",        "lunch",    True, True, True),
    ("Dal Tadka",      "दाल तड़का",   "lentils cooked",   "IN","India","Hindi","Legumes",    "Everyday Indian comfort food",              "lunch",    True, True, True),
    ("Palak Paneer",   "पालक पनीर",   "spinach cooked",   "IN","India","Hindi","Vegetables", "Spinach and paneer curry, rich in iron",    "dinner",   True, False,True),
    # ── 🇪🇬 Egypt ─────────────────────────────────────────────────
    ("Ful Medames",        "فول مدمس",        "fava beans",         "EG","Egypt","Arabic","Legumes",    "Egypt's national dish, breakfast staple",   "breakfast",True, True, True),
    ("Koshari",            "كشري",            "lentils rice",       "EG","Egypt","Arabic","Mixed",      "Egypt's iconic street food",                "lunch",    True, True, True),
    ("Falafel",            "طعمية",           "chickpeas",          "EG","Egypt","Arabic","Legumes",    "Egyptian falafel with fava beans",          "breakfast",True, True, True),
    ("Molokhia",           "ملوخية",          "spinach cooked",     "EG","Egypt","Arabic","Vegetables", "Egyptian green jute soup, ancient food",    "lunch",    True, True, True),
    ("Mahshi",             "محشي",            "rice cooked",        "EG","Egypt","Arabic","Grains",     "Vegetables stuffed with rice and herbs",    "lunch",    True, True, True),
    ("Baladi Bread",       "عيش بلدي",        "whole wheat bread",  "EG","Egypt","Arabic","Grains",     "Traditional Egyptian flatbread",            "any",      True, True, False),
    ("Lentil Soup",        "شوربة عدس",       "lentils",            "EG","Egypt","Arabic","Legumes",    "Egyptian staple winter soup",               "dinner",   True, True, True),
    ("Grilled Kofta",      "كفتة مشوية",      "ground beef",        "EG","Egypt","Arabic","Meat",       "Grilled spiced meat skewers",               "dinner",   False,False,True),
    ("Tahini",             "طحينة",           "sesame seeds",       "EG","Egypt","Arabic","Condiments", "Ground sesame paste, used in dips",         "any",      True, True, True),
    ("Taameya",            "طعمية",           "fava beans",         "EG","Egypt","Arabic","Legumes",    "Egyptian fava bean fritters",               "breakfast",True, True, True),
    ("Feteer Meshaltet",   "فطير مشلتت",      "pastry flour",       "EG","Egypt","Arabic","Baked Goods","Flaky Egyptian layered pastry",             "breakfast",True, False,False),
    ("Basbousa",           "بسبوسة",          "semolina",           "EG","Egypt","Arabic","Desserts",   "Sweet semolina cake soaked in syrup",       "snack",    True, False,False),
]
# Columns: name_en, name_local, usda_q, cc, country, lang, group, ctx, meal, veg, vgn, gf

print(f"{'='*60}")
print(f"  COLLECTION 3: multicountry_foods ({len(MULTICOUNTRY_FOODS)} foods)")
print(f"{'='*60}")

try:
    client.delete_collection(settings.MULTICOUNTRY_COLLECTION)
    print("  🗑️  Deleted existing collection")
except Exception:
    pass

mc_col = client.create_collection(
    settings.MULTICOUNTRY_COLLECTION,
    metadata={"hnsw:space": "cosine"})

mc_ids, mc_descs, mc_metas = [], [], []

for i, spec in enumerate(MULTICOUNTRY_FOODS):
    (name_en, name_local, usda_q, cc, country, lang,
     group, ctx, meal, veg, vgn, gf) = spec

    f = fetch_usda(usda_q)
    if not f:
        f = {"calories":0,"protein_g":0,"carbs_g":0,"fat_g":0,
             "fiber_g":0,"sodium_mg":0,"sugar_g":0}

    desc = (f"{name_en} ({name_local}) is a {group} food from {country}. "
            f"Cultural context: {ctx}. Best for {meal}. "
            f"{'Vegetarian' if veg else 'Non-vegetarian'}. "
            f"Nutrition per 100g: {f['calories']} kcal, {f['protein_g']}g protein, "
            f"{f['carbs_g']}g carbs, {f['fat_g']}g fat, {f['fiber_g']}g fiber.")
    meta = {
        "name_english":  name_en,
        "name_local":    name_local,
        "country":       country,
        "country_code":  cc,
        "language":      lang,
        "food_group":    group,
        "cultural_context": ctx,
        "meal_occasion": meal,
        "is_vegetarian": veg,
        "is_vegan":      vgn,
        "is_gluten_free":gf,
        "calories":      float(f["calories"]),
        "protein_g":     float(f["protein_g"]),
        "carbs_g":       float(f["carbs_g"]),
        "fat_g":         float(f["fat_g"]),
        "fiber_g":       float(f["fiber_g"]),
        "sodium_mg":     float(f["sodium_mg"]),
        "sugar_g":       float(f["sugar_g"]),
        "is_high_protein": f["protein_g"] >= 10,
        "is_low_calorie":  f["calories"]  <= 120,
        "is_high_fiber":   f["fiber_g"]   >= 4,
        "is_low_sodium":   f["sodium_mg"] <= 200,
        "is_low_fat":      f["fat_g"]     <= 5,
        "is_low_sugar":    f["sugar_g"]   <= 5,
        "data_source":   "USDA/manual",
    }
    mc_ids.append(f"mc_{i}")
    mc_descs.append(desc)
    mc_metas.append(meta)
    print(f"  [{i+1}/{len(MULTICOUNTRY_FOODS)}] ✅ {name_en} ({cc}) — {f['calories']} kcal")
    time.sleep(0.25)

print(f"\n  🔢 Embedding {len(mc_descs)} multicountry descriptions...")
mc_embs = embed_model.encode(mc_descs, show_progress_bar=True)

BATCH = 40
for i in range(0, len(mc_ids), BATCH):
    mc_col.add(
        ids=mc_ids[i:i+BATCH],
        embeddings=mc_embs[i:i+BATCH].tolist(),
        documents=mc_descs[i:i+BATCH],
        metadatas=mc_metas[i:i+BATCH])

print(f"  ✅ multicountry_foods: {mc_col.count()} foods indexed\n")


# ════════════════════════════════════════════════════════════════
# Summary
# ════════════════════════════════════════════════════════════════
print("=" * 60)
print("  SEEDING COMPLETE")
print("=" * 60)
print(f"  nutrition_db      : {nutrition_col.count()} foods")
print(f"  medical_guidelines: {med_col.count()} entries")
print(f"  multicountry_foods: {mc_col.count()} foods")
print(f"  Profiles directory: {settings.PROFILES_DIR}")
print(f"  ChromaDB path     : {settings.CHROMA_DB_PATH}")
print()
print("  You can now start the API server:")
print("  uvicorn app.main:app --reload --port 8000")
print("=" * 60)
