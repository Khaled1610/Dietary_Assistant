"""
app/routers/nutrition.py
------------------------
/nutrition-info  — Food nutrition data lookup
  POST /nutrition-info/search  → semantic search across food DB
  GET  /nutrition-info/{food_name} → single food lookup via USDA API
"""

import time
from fastapi import APIRouter, HTTPException, Depends, Query, status

from app.models.schemas import (
    NutritionSearchRequest, NutritionSearchResponse,
    NutritionInfoResponse,
)
from app.core.config import get_settings
from app.core.engine import DietaryEngine, get_engine

import requests as http_requests

settings = get_settings()
router   = APIRouter(prefix="/nutrition-info", tags=["Nutrition Info"])


def _meta_to_info(m: dict, similarity: float) -> NutritionInfoResponse:
    return NutritionInfoResponse(
        name          = m.get("name_english", m.get("name", "?")),
        name_local    = m.get("name_local"),
        country       = m.get("country"),
        food_group    = m.get("food_group"),
        calories      = float(m.get("calories",  0)),
        protein_g     = float(m.get("protein_g", 0)),
        carbs_g       = float(m.get("carbs_g",   0)),
        fat_g         = float(m.get("fat_g",     0)),
        fiber_g       = float(m.get("fiber_g",   0)),
        sodium_mg     = float(m.get("sodium_mg", 0)),
        sugar_g       = float(m.get("sugar_g",   0)),
        is_vegetarian = m.get("is_vegetarian"),
        is_vegan      = m.get("is_vegan"),
        is_gluten_free= m.get("is_gluten_free"),
        data_source   = m.get("data_source"),
        similarity    = similarity,
    )


@router.post(
    "/search",
    response_model=NutritionSearchResponse,
    summary="Search foods by natural language query",
)
async def search_nutrition(
    body: NutritionSearchRequest,
    engine: DietaryEngine = Depends(get_engine),
):
    """
    Semantic search across the food database.

    Supports natural language queries like:
    - `"high protein low fat breakfast"`
    - `"Egyptian vegetarian lunch"`
    - `"foods good for hypertension"`

    Optionally filter by **country**, **vegetarian**, or **vegan**.
    """
    filter_conds = []

    if body.country_code:
        filter_conds.append({"country_code": {"$eq": body.country_code.value}})
    if body.vegan_only:
        filter_conds.append({"is_vegan": {"$eq": True}})
    elif body.vegetarian_only:
        filter_conds.append({"is_vegetarian": {"$eq": True}})

    chroma_filter = None
    if len(filter_conds) == 1: chroma_filter = filter_conds[0]
    elif len(filter_conds) > 1: chroma_filter = {"$and": filter_conds}

    # Prefer multicountry collection when filtering by country
    collection = (engine.mc_col if (engine.mc_col and body.country_code)
                  else engine.nutrition_col)

    results = engine.search(
        body.query, top_k=body.top_k,
        filters=chroma_filter, collection=collection)

    if not results and chroma_filter:
        # Fallback: retry without filter
        results = engine.search(body.query, top_k=body.top_k,
                                collection=engine.nutrition_col)

    items = [_meta_to_info(r["metadata"], r["similarity"]) for r in results]

    return NutritionSearchResponse(
        query   = body.query,
        results = items,
        count   = len(items),
    )


@router.get(
    "/{food_name}",
    response_model=NutritionInfoResponse,
    summary="Look up a specific food by name via USDA API",
)
async def get_food_nutrition(
    food_name: str,
    engine: DietaryEngine = Depends(get_engine),
):
    """
    Fetch nutrition data for a specific food directly from the **USDA FoodData Central API**.

    Returns per-100g values for: calories, protein, carbs, fat, fiber, sodium, sugar.

    > Note: This endpoint makes a live API call and may take 1–2 seconds.
    """
    try:
        resp = http_requests.get(
            f"{settings.USDA_BASE_URL}/foods/search",
            params={
                "query":    food_name,
                "api_key":  settings.USDA_API_KEY,
                "pageSize": 1,
                "dataType": "SR Legacy,Foundation",
            },
            timeout=10,
        )
        resp.raise_for_status()
        foods = resp.json().get("foods", [])
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"USDA API error: {str(e)}")

    if not foods:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Food '{food_name}' not found in USDA database.")

    f  = foods[0]
    ns = f.get("foodNutrients", [])

    def gn(kws):
        for n in ns:
            if any(kw in n.get("nutrientName", "").lower() for kw in kws):
                return round(n.get("value", 0), 2)
        return 0.0

    return NutritionInfoResponse(
        name          = f.get("description", food_name).title(),
        name_local    = None,
        country       = "US",
        food_group    = f.get("foodCategory"),
        calories      = gn(["energy", "calorie"]),
        protein_g     = gn(["protein"]),
        carbs_g       = gn(["carbohydrate"]),
        fat_g         = gn(["total lipid", "fat"]),
        fiber_g       = gn(["fiber"]),
        sodium_mg     = gn(["sodium"]),
        sugar_g       = gn(["sugar"]),
        is_vegetarian = None,
        is_vegan      = None,
        is_gluten_free= None,
        data_source   = "USDA FoodData Central",
        similarity    = 1.0,
    )


@router.get(
    "",
    response_model=NutritionSearchResponse,
    summary="Quick food search via query param",
)
async def quick_search(
    q:    str  = Query(..., min_length=1, description="Search query", examples=["lentil soup"]),
    top_k:int  = Query(default=5, ge=1, le=20),
    engine: DietaryEngine = Depends(get_engine),
):
    """
    Quick GET-based food search. Useful for testing directly from the browser.

    Example: `GET /nutrition-info?q=high+fiber+breakfast&top_k=3`
    """
    results = engine.search(q, top_k=top_k, collection=engine.nutrition_col)
    items   = [_meta_to_info(r["metadata"], r["similarity"]) for r in results]
    return NutritionSearchResponse(query=q, results=items, count=len(items))
