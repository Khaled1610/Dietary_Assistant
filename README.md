# 🥗 AI Dietary Assistant API

A personalized, multilingual dietary recommendation API powered by RAG,
collaborative filtering, and medical-aware nutrition guidelines.

---

## 📁 Project Structure

```
dietary_api/
├── app/
│   ├── __init__.py
│   ├── main.py                  ← FastAPI app entry point
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py            ← Settings (env vars)
│   │   └── engine.py            ← ML engine singleton
│   ├── models/
│   │   ├── __init__.py
│   │   └── schemas.py           ← Pydantic v2 schemas
│   └── routers/
│       ├── __init__.py
│       ├── profile.py           ← /profile endpoints
│       ├── chat.py              ← /chat endpoints
│       ├── meal_plan.py         ← /meal-plan endpoint
│       └── nutrition.py         ← /nutrition-info endpoints
├── scripts/
│   └── seed_database.py         ← Run ONCE to build ChromaDB
├── tests/
│   ├── conftest.py
│   └── test_api.py              ← 35+ endpoint tests
├── user_profiles/               ← Auto-created, stores user JSON files
├── dietary_chroma_db/           ← Auto-created by seed_database.py
├── .env.example                 ← Copy to .env and edit
├── pytest.ini
├── requirements.txt
└── README.md
```

---

## 🚀 Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

> **GPU (optional):** If you have a CUDA GPU, PyTorch will use it automatically
> for faster FLAN-T5 inference. CPU works fine too.

### 2. Configure (optional)

```bash
cp .env.example .env
# Edit .env if you want to change the USDA key, model, or paths
```

### 3. Seed the database (run ONCE)

```bash
cd dietary_api
python scripts/seed_database.py
```

This will:
- Fetch ~200 foods from the USDA FoodData Central API
- Build 3 ChromaDB collections:  `nutrition_db`, `medical_guidelines`, `multicountry_foods`
- Save a `foods_nutrition_db.csv` backup
- Takes ~5–8 minutes on first run

### 4. Start the server

```bash
uvicorn app.main:app --reload --port 8000
```

### 5. Open the interactive docs

- **Swagger UI:** http://localhost:8000/docs
- **ReDoc:**       http://localhost:8000/redoc
- **OpenAPI JSON:**http://localhost:8000/openapi.json

### 6. Run tests

```bash
pytest tests/test_api.py -v
```

---

## 🌐 Running in Google Colab

```python
# 1. Upload the dietary_api/ folder via Files panel
# 2. Install dependencies
!pip install -r /content/dietary_api/requirements.txt

# 3. Seed the database
%cd /content/dietary_api
!python scripts/seed_database.py

# 4. Start server in background
import threading, uvicorn, sys
sys.path.insert(0, '/content/dietary_api')

def run():
    uvicorn.run('app.main:app', host='0.0.0.0', port=8000, log_level='warning')

t = threading.Thread(target=run, daemon=True)
t.start()

import time; time.sleep(20)  # wait for models to load
print("Server ready at http://localhost:8000/docs")
```

---

## 📡 API Endpoints

### Health
| Method | Path | Description |
|--------|------|-------------|
| GET | `/` | Health check + model info |
| GET | `/health` | Liveness probe |

### Profile
| Method | Path | Description |
|--------|------|-------------|
| POST | `/profile` | Create a new user profile |
| GET | `/profile/{user_id}` | Get profile |
| PATCH | `/profile/{user_id}` | Partial update |
| DELETE | `/profile/{user_id}` | Delete profile |
| POST | `/profile/{user_id}/rate` | Rate a food (triggers learning system) |
| GET | `/profile/{user_id}/recommendations` | Collaborative filtering recommendations |

### Chat
| Method | Path | Description |
|--------|------|-------------|
| POST | `/chat` | Send message → get personalized dietary answer |
| GET | `/chat/history/{user_id}` | Get conversation history |
| DELETE | `/chat/history/{user_id}` | Clear conversation history |

### Meal Plan
| Method | Path | Description |
|--------|------|-------------|
| POST | `/meal-plan` | Generate 1–7 day personalized meal plan |

### Nutrition Info
| Method | Path | Description |
|--------|------|-------------|
| POST | `/nutrition-info/search` | Semantic food search |
| GET | `/nutrition-info` | Quick search (`?q=your+query`) |
| GET | `/nutrition-info/{food_name}` | Direct USDA API lookup |

---

## 💬 Example: Create a profile and chat

```python
import httpx

BASE = "http://localhost:8000"

# 1. Create profile
profile = httpx.post(f"{BASE}/profile", json={
    "name":                "Ahmed",
    "country":             "EG",
    "language":            "ar",
    "age":                 45,
    "medical_conditions":  ["diabetes"],
    "dietary_preferences": ["vegetarian"],
}).json()

user_id = profile["user_id"]

# 2. Chat (Arabic supported)
response = httpx.post(f"{BASE}/chat", json={
    "user_id": user_id,
    "message": "ما هي الأطعمة المناسبة لمريض السكر في مصر؟",
}, timeout=60).json()

print(response["answer"])

# 3. Rate a food
httpx.post(f"{BASE}/profile/{user_id}/rate", json={
    "food_name":  "Ful Medames",
    "rating":     5.0,
    "food_group": "Legumes",
})

# 4. Generate a 3-day meal plan
plan = httpx.post(f"{BASE}/meal-plan", json={
    "user_id":        user_id,
    "days":           3,
    "calorie_target": 1800,
    "include_snacks": True,
}, timeout=120).json()

for day in plan["days"]:
    print(f"Day {day['day']}: {day['total_kcal']} kcal")
    for meal in day["meals"]:
        print(f"  {meal['meal_type']}: {[f['name'] for f in meal['foods']]}")
```

---

## 🩺 Medical Conditions Supported

| Condition | Dietary filters applied |
|-----------|------------------------|
| `diabetes` | Low sugar + high fiber foods |
| `hypertension` | Low sodium foods |
| `heart_disease` | Low fat + low sodium foods |
| `obesity` | Low calorie + high protein foods |
| `kidney_disease` | Low sodium foods |
| `celiac` | Gluten-free foods |
| `ibs` | General guidance |

---

## 🌍 Countries & Languages

| Country | Code | Language |
|---------|------|----------|
| United States | `US` | English (`en`) |
| United Kingdom | `GB` | English (`en`) |
| India | `IN` | Hindi (`hi`) |
| Egypt | `EG` | Arabic (`ar`) |

The `/chat` endpoint **auto-detects** the query language and responds in the same language.

---

## 🛡️ Safety Features

- **Input sanitizer:** Blocks dosage requests, jailbreak attempts, stop-medication prompts
- **Output validator:** Hard-blocks responses claiming to cure/treat/prescribe
- **Tiered disclaimers:** standard / caution / warning / sensitive topic / low confidence
- **Confidence scoring:** 5-component weighted score (0–1) on every response
- **Allergen exclusion:** Foods containing user's allergens never appear in results

---

## 🔧 Configuration (`.env`)

| Variable | Default | Description |
|----------|---------|-------------|
| `USDA_API_KEY` | (provided) | FoodData Central API key |
| `EMBED_MODEL_NAME` | `all-MiniLM-L6-v2` | Sentence-transformer model |
| `LLM_MODEL_NAME` | `google/flan-t5-base` | Generation model |
| `LLM_MAX_TOKENS` | `250` | Max tokens to generate |
| `CHROMA_DB_PATH` | `./dietary_chroma_db` | ChromaDB storage path |
| `PROFILES_DIR` | `./user_profiles` | User profiles directory |
| `MAX_CHAT_HISTORY` | `20` | Turns kept per user |
| `MAX_MEAL_PLAN_DAYS` | `7` | Max days in a meal plan |

---

## 🧪 Tests

```bash
# Run all tests
pytest tests/test_api.py -v

# Run a specific class
pytest tests/test_api.py::TestChat -v

# Run with coverage
pytest tests/test_api.py --cov=app --cov-report=term-missing
```

Test classes:
- `TestHealth` — API liveness
- `TestProfile` — CRUD + rating + CF recommendations
- `TestChat` — RAG, safety blocking, language detection, memory
- `TestMealPlan` — Plan generation, macros, validation
- `TestNutritionInfo` — Semantic search, USDA lookup
- `TestFullJourney` — End-to-end integration test
- `TestValidation` — Pydantic edge cases
