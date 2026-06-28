"""
app/routers/meal_plan.py
------------------------
/meal-plan  — Generate personalised daily meal plans
  POST /meal-plan  → generate a 1-7 day meal plan for a user
"""

import os, json
from typing import Optional
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Depends, status

from app.models.schemas import (
    MealPlanRequest, MealPlanResponse, DayPlan,
    SingleMeal, FoodItem, MealType,
)
from app.core.config import get_settings
from app.core.engine import DietaryEngine, get_engine, CONDITION_FOOD_MAP

settings = get_settings()
router   = APIRouter(prefix="/meal-plan", tags=["Meal Plan"])

# ── Meal calorie targets (% of daily total) ──────────────────────
MEAL_SPLITS = {
    MealType.BREAKFAST: 0.25,
    MealType.LUNCH:     0.35,
    MealType.DINNER:    0.30,
    MealType.SNACK:     0.10,
}

MEAL_QUERIES = {
    MealType.BREAKFAST: ["healthy breakfast high fiber", "morning protein breakfast"],
    MealType.LUNCH:     ["balanced lunch protein carbs", "nutritious midday meal"],
    MealType.DINNER:    ["light dinner low fat", "evening meal lean protein"],
    MealType.SNACK:     ["healthy low calorie snack", "nutritious between meal snack"],
}

# Condition-specific meal query modifiers
CONDITION_MEAL_MODIFIERS = {
    "diabetes":      "low sugar low glycemic",
    "hypertension":  "low sodium potassium rich",
    "heart_disease": "low fat omega-3 high fiber",
    "obesity":       "low calorie high protein filling",
    "kidney_disease":"low sodium low potassium",
}


def _load_profile(user_id: str) -> dict:
    path = os.path.join(settings.PROFILES_DIR, f"{user_id}.json")
    if not os.path.exists(path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile '{user_id}' not found.")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _build_meal(
    engine:        DietaryEngine,
    meal_type:     MealType,
    query:         str,
    chroma_filter: Optional[dict],
    calorie_target: float,
    allergens:     list,
    collection,
) -> SingleMeal:
    """
    Build one meal by searching for appropriate foods and
    selecting enough to approximate the calorie target.
    """
    results = engine.search(query, top_k=10, filters=chroma_filter, collection=collection)
    if not results:
        results = engine.search(query, top_k=10, collection=engine.nutrition_col)

    # Filter allergens
    results = [r for r in results
               if not any(a in r["metadata"].get("name", "").lower() or
                          a in r["metadata"].get("name_english", "").lower()
                          for a in allergens)]

    # Greedily pick foods until we hit ~80-100% of the meal calorie target
    selected, total_kcal = [], 0.0
    for r in results[:6]:
        m    = r["metadata"]
        kcal = float(m.get("calories", 0))
        if kcal <= 0: continue
        if total_kcal + kcal > calorie_target * 1.15:
            continue
        selected.append(r)
        total_kcal += kcal
        if total_kcal >= calorie_target * 0.80:
            break

    food_items = [
        FoodItem(
            name        = r["metadata"].get("name_english", r["metadata"].get("name", "?")),
            name_local  = r["metadata"].get("name_local"),
            country     = r["metadata"].get("country"),
            calories    = float(r["metadata"].get("calories", 0)),
            protein_g   = float(r["metadata"].get("protein_g", 0)),
            carbs_g     = float(r["metadata"].get("carbs_g", 0)),
            fat_g       = float(r["metadata"].get("fat_g", 0)),
            fiber_g     = float(r["metadata"].get("fiber_g", 0)),
            sodium_mg   = float(r["metadata"].get("sodium_mg", 0)),
            similarity  = r["similarity"],
        )
        for r in selected
    ]

    meal_notes = {
        MealType.BREAKFAST: "Start the day with a balanced, energy-boosting meal.",
        MealType.LUNCH:     "A balanced midday meal to sustain energy through the afternoon.",
        MealType.DINNER:    "A lighter evening meal that is easy to digest.",
        MealType.SNACK:     "A nutritious snack to bridge meals and avoid overeating.",
    }

    return SingleMeal(
        meal_type  = meal_type,
        foods      = food_items,
        total_kcal = round(total_kcal, 1),
        notes      = meal_notes.get(meal_type, ""),
    )


@router.post(
    "",
    response_model=MealPlanResponse,
    summary="Generate a personalised daily meal plan",
)
async def generate_meal_plan(
    body: MealPlanRequest,
    engine: DietaryEngine = Depends(get_engine),
):
    """
    Generate a **1–7 day personalised meal plan** tailored to the user's:

    - Medical conditions (diabetes → low-sugar foods, hypertension → low-sodium, etc.)
    - Dietary preferences (vegetarian, vegan, gluten-free, halal, etc.)
    - Allergies (excluded from all meals)
    - Country / cultural food preference
    - Calorie target (default 2000 kcal/day if not specified)

    Each day contains **breakfast, lunch, dinner**, and optionally **a snack**.
    """
    profile    = _load_profile(body.user_id)
    conditions = profile.get("medical_conditions", [])
    prefs      = profile.get("dietary_preferences", [])
    allergens  = profile.get("allergies", [])
    country    = (body.country_override.value
                  if body.country_override
                  else profile.get("country", "US"))

    # Default calorie target (auto-estimate if not provided)
    if body.calorie_target:
        daily_kcal = float(body.calorie_target)
    else:
        # Simple Harris-Benedict estimate
        w = profile.get("weight_kg") or 70.0
        h = profile.get("height_cm") or 170.0
        a = profile.get("age")       or 35
        # BMR (Mifflin-St Jeor, assume moderate activity)
        bmr = 10 * w + 6.25 * h - 5 * a + 5    # male approx
        daily_kcal = round(bmr * 1.55)           # moderate activity
        # Condition adjustments
        if "obesity" in conditions:
            daily_kcal = max(1200, daily_kcal - 500)  # 500 kcal deficit
        if "diabetes" in conditions:
            daily_kcal = min(daily_kcal, 2000)        # cap for diabetes

    # Build ChromaDB filter
    filter_conds = []
    for cond in conditions:
        cf = CONDITION_FOOD_MAP.get(cond, {}).get("recommended_filters")
        if cf: filter_conds.append(cf)
    if "vegetarian" in prefs:
        filter_conds.append({"is_vegetarian": {"$eq": True}})
    if "vegan" in prefs:
        filter_conds.append({"is_vegan": {"$eq": True}})

    chroma_filter = None
    if len(filter_conds) == 1: chroma_filter = filter_conds[0]
    elif len(filter_conds) > 1: chroma_filter = {"$and": filter_conds}

    # Condition modifier for query strings
    cond_modifier = " ".join(
        CONDITION_MEAL_MODIFIERS.get(c, "") for c in conditions).strip()

    # Choose collection
    collection = engine.mc_col or engine.nutrition_col
    # Add country filter
    if engine.mc_col and country in ("US", "GB", "IN", "EG"):
        cf_country = {"country_code": {"$eq": country}}
        chroma_filter = ({"$and": [chroma_filter, cf_country]}
                         if chroma_filter else cf_country)

    # Define meal types for the plan
    meal_types = list(MEAL_SPLITS.keys())
    if not body.include_snacks:
        meal_types = [m for m in meal_types if m != MealType.SNACK]
        # Redistribute snack calories
        adj = {MealType.BREAKFAST: 0.28, MealType.LUNCH: 0.39, MealType.DINNER: 0.33}
        splits = adj
    else:
        splits = MEAL_SPLITS

    # ── Generate each day ────────────────────────────────────────
    today = date.today()
    days  = []

    for day_num in range(1, body.days + 1):
        day_date  = today + timedelta(days=day_num - 1)
        day_meals = []

        for meal_type in meal_types:
            meal_kcal = daily_kcal * splits[meal_type]
            # Rotate queries per day to add variety
            query_options = MEAL_QUERIES[meal_type]
            base_query    = query_options[(day_num - 1) % len(query_options)]
            query         = f"{base_query} {cond_modifier}".strip()

            meal = _build_meal(
                engine, meal_type, query,
                chroma_filter, meal_kcal, allergens, collection)
            day_meals.append(meal)

        total_day_kcal = round(sum(m.total_kcal for m in day_meals), 1)

        # Aggregate macros
        macros = {"protein_g": 0.0, "carbs_g": 0.0, "fat_g": 0.0, "fiber_g": 0.0}
        for meal in day_meals:
            for food in meal.foods:
                macros["protein_g"] += food.protein_g
                macros["carbs_g"]   += food.carbs_g
                macros["fat_g"]     += food.fat_g
                macros["fiber_g"]   += food.fiber_g
        macros = {k: round(v, 1) for k, v in macros.items()}

        days.append(DayPlan(
            day        = day_num,
            date_label = day_date.strftime("%A, %d %B %Y"),
            meals      = day_meals,
            total_kcal = total_day_kcal,
            macros     = macros,
        ))

    avg_kcal = round(sum(d.total_kcal for d in days) / len(days), 1)

    # Build personalised plan notes
    note_parts = [f"This {body.days}-day plan is tailored for {profile['name']}."]
    if conditions:
        note_parts.append(
            f"Optimised for: {', '.join(c.replace('_', ' ').title() for c in conditions)}.")
    if prefs:
        note_parts.append(f"Diet: {', '.join(p.replace('_', ' ') for p in prefs)}.")
    note_parts.append(
        f"Target: ~{int(daily_kcal)} kcal/day. Actual average: {avg_kcal} kcal/day.")
    if allergens:
        note_parts.append(f"Allergens excluded: {', '.join(allergens)}.")

    return MealPlanResponse(
        user_id        = body.user_id,
        days           = days,
        avg_daily_kcal = avg_kcal,
        notes          = " ".join(note_parts),
        disclaimer     = settings.DISCLAIMER_EN,
    )
