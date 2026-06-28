"""
app/routers/profile.py
----------------------
/profile  — User profile management
  POST   /profile              → create profile
  GET    /profile/{user_id}    → get profile
  PATCH  /profile/{user_id}    → partial update
  DELETE /profile/{user_id}    → delete profile
  POST   /profile/{user_id}/rate → rate a food (triggers learning)
  GET    /profile/{user_id}/recommendations → CF recommendations
"""

import os, json, uuid
from datetime import datetime
from collections import defaultdict
from typing import List

from fastapi import APIRouter, HTTPException, Depends, status
from fastapi.responses import JSONResponse

from app.models.schemas import (
    ProfileCreateRequest, ProfileUpdateRequest,
    FoodRatingRequest, ProfileResponse, SuccessResponse,
)
from app.core.config import get_settings
from app.core.engine import DietaryEngine, get_engine

settings = get_settings()
router   = APIRouter(prefix="/profile", tags=["Profile"])

os.makedirs(settings.PROFILES_DIR, exist_ok=True)

LEARNING_RATE = 0.15
DECAY_RATE    = 0.02
MIN_AFF, MAX_AFF = -2.0, 2.0


# ── Persistence helpers ──────────────────────────────────────────

def _profile_path(user_id: str) -> str:
    return os.path.join(settings.PROFILES_DIR, f"{user_id}.json")

def _load_raw(user_id: str) -> dict:
    path = _profile_path(user_id)
    if not os.path.exists(path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile '{user_id}' not found.")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def _save_raw(data: dict) -> None:
    data["updated_at"] = datetime.now().isoformat()
    path = _profile_path(data["user_id"])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def _to_response(data: dict) -> ProfileResponse:
    return ProfileResponse(
        user_id             = data["user_id"],
        name                = data["name"],
        country             = data["country"],
        language            = data["language"],
        age                 = data.get("age"),
        weight_kg           = data.get("weight_kg"),
        height_cm           = data.get("height_cm"),
        medical_conditions  = data.get("medical_conditions", []),
        dietary_preferences = data.get("dietary_preferences", []),
        allergies           = data.get("allergies", []),
        liked_foods         = data.get("liked_foods", {}),
        disliked_foods      = data.get("disliked_foods", {}),
        total_queries       = data.get("total_queries", 0),
        preference_scores   = data.get("preference_scores", {}),
        created_at          = data.get("created_at", ""),
        updated_at          = data.get("updated_at", ""),
    )


# ── Routes ───────────────────────────────────────────────────────

@router.post(
    "",
    response_model=ProfileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new user profile",
)
async def create_profile(body: ProfileCreateRequest):
    """
    Create a new user profile.

    - **name**: Display name
    - **country**: ISO country code (US / GB / IN / EG / other)
    - **language**: Query/response language (en / ar / hi)
    - **medical_conditions**: List of conditions affecting dietary recommendations
    - **dietary_preferences**: Vegetarian, vegan, gluten-free, halal, etc.
    - **allergies**: Free-text list of allergens (e.g. `["peanuts", "shellfish"]`)
    """
    user_id = str(uuid.uuid4())[:8]
    now     = datetime.now().isoformat()
    data = {
        "user_id":             user_id,
        "name":                body.name,
        "country":             body.country.value,
        "language":            body.language.value,
        "age":                 body.age,
        "weight_kg":           body.weight_kg,
        "height_cm":           body.height_cm,
        "medical_conditions":  [c.value for c in body.medical_conditions],
        "dietary_preferences": [p.value for p in body.dietary_preferences],
        "allergies":           body.allergies,
        "liked_foods":         {},
        "disliked_foods":      {},
        "meal_history":        [],
        "preference_scores":   {},
        "total_queries":       0,
        "created_at":          now,
        "updated_at":          now,
    }
    _save_raw(data)
    return _to_response(data)


@router.get(
    "/{user_id}",
    response_model=ProfileResponse,
    summary="Get a user profile",
)
async def get_profile(user_id: str):
    """Retrieve a user profile by ID."""
    return _to_response(_load_raw(user_id))


@router.patch(
    "/{user_id}",
    response_model=ProfileResponse,
    summary="Partially update a user profile",
)
async def update_profile(user_id: str, body: ProfileUpdateRequest):
    """
    Partially update a profile. Only the fields you provide are changed.

    Sending `medical_conditions: ["diabetes", "hypertension"]` **replaces**
    the existing list entirely. Send `null` / omit the field to leave it unchanged.
    """
    data = _load_raw(user_id)

    if body.name                is not None: data["name"]                = body.name
    if body.country             is not None: data["country"]             = body.country.value
    if body.language            is not None: data["language"]            = body.language.value
    if body.age                 is not None: data["age"]                 = body.age
    if body.weight_kg           is not None: data["weight_kg"]           = body.weight_kg
    if body.height_cm           is not None: data["height_cm"]           = body.height_cm
    if body.medical_conditions  is not None:
        data["medical_conditions"]  = [c.value for c in body.medical_conditions]
    if body.dietary_preferences is not None:
        data["dietary_preferences"] = [p.value for p in body.dietary_preferences]
    if body.allergies           is not None:
        data["allergies"] = [a.strip().lower() for a in body.allergies]

    _save_raw(data)
    return _to_response(data)


@router.delete(
    "/{user_id}",
    response_model=SuccessResponse,
    summary="Delete a user profile",
)
async def delete_profile(user_id: str):
    """Permanently delete a user profile and all associated data."""
    path = _profile_path(user_id)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail=f"Profile '{user_id}' not found.")
    os.remove(path)
    return SuccessResponse(message=f"Profile '{user_id}' deleted successfully.")


@router.post(
    "/{user_id}/rate",
    response_model=SuccessResponse,
    summary="Rate a food — triggers the learning system",
)
async def rate_food(
    user_id: str,
    body: FoodRatingRequest,
    engine: DietaryEngine = Depends(get_engine),
):
    """
    Submit a rating (1–5 ★) for a food item.

    This triggers the **learning system**:
    - Updates `liked_foods` / `disliked_foods`
    - Adjusts the food-group **affinity score** (used to re-rank future results)
    - Logs the meal to `meal_history`

    Ratings ≥ 3.5 → liked. Ratings < 3.5 → disliked.
    """
    data = _load_raw(user_id)
    fn   = body.food_name.lower()

    # Update liked / disliked
    if body.rating >= 3.5:
        if fn not in data["liked_foods"]:
            data["liked_foods"][fn] = {"count": 0, "total_rating": 0.0, "avg_rating": 0.0}
        entry = data["liked_foods"][fn]
        entry["count"]        += 1
        entry["total_rating"] += body.rating
        entry["avg_rating"]    = round(entry["total_rating"] / entry["count"], 2)
        entry["last_liked"]    = datetime.now().isoformat()
        data["disliked_foods"].pop(fn, None)
    else:
        data["disliked_foods"][fn] = {
            "count":        data["disliked_foods"].get(fn, {}).get("count", 0) + 1,
            "last_disliked":datetime.now().isoformat(),
        }
        data["liked_foods"].pop(fn, None)

    # Affinity learning
    normalised = (body.rating - 3.0) / 2.0
    scores     = data.get("preference_scores", {})
    old        = scores.get(body.food_group, 0.0)
    new        = max(MIN_AFF, min(MAX_AFF, old + LEARNING_RATE * normalised))
    scores[body.food_group] = round(new, 4)
    for grp in list(scores.keys()):
        if grp != body.food_group:
            scores[grp] = round(scores[grp] * (1 - DECAY_RATE), 4)
    data["preference_scores"] = scores

    # Meal history
    data.setdefault("meal_history", []).append({
        "food":      body.food_name,
        "meal_type": body.meal_type.value,
        "date":      datetime.now().isoformat(),
        "rating":    body.rating,
    })
    data["meal_history"] = data["meal_history"][-200:]

    _save_raw(data)
    stars = "★" * int(body.rating) + "☆" * (5 - int(body.rating))
    return SuccessResponse(
        message=f"Rating saved.",
        data={
            "food":           body.food_name,
            "rating":         body.rating,
            "stars":          stars,
            "food_group":     body.food_group,
            "old_affinity":   round(old, 4),
            "new_affinity":   round(new, 4),
            "affinity_delta": round(new - old, 4),
        },
    )


@router.get(
    "/{user_id}/recommendations",
    response_model=SuccessResponse,
    summary="Get collaborative-filtering food recommendations",
)
async def get_recommendations(
    user_id: str,
    top_k: int = 5,
    engine: DietaryEngine = Depends(get_engine),
):
    """
    Collaborative-filtering recommendations.

    Finds users with similar food preferences and recommends
    foods they liked that the target user hasn't tried yet.
    Allergens are automatically excluded.
    """
    # Load all profiles for CF
    profiles = []
    for fname in os.listdir(settings.PROFILES_DIR):
        if not fname.endswith(".json"): continue
        with open(os.path.join(settings.PROFILES_DIR, fname), "r") as f:
            profiles.append(json.load(f))

    if len(profiles) < 2:
        return SuccessResponse(
            message="Not enough users for collaborative filtering yet.",
            data={"recommendations": []})

    # Build rating matrix
    target = _load_raw(user_id)
    all_foods = set()
    for p in profiles:
        all_foods.update(p.get("liked_foods", {}).keys())
        all_foods.update(p.get("disliked_foods", {}).keys())

    food_idx = {f: i for i, f in enumerate(sorted(all_foods))}
    user_idx = {p["user_id"]: i for i, p in enumerate(profiles)}

    import numpy as np
    from sklearn.metrics.pairwise import cosine_similarity

    matrix = np.zeros((len(profiles), len(food_idx)))
    for p in profiles:
        u = user_idx[p["user_id"]]
        for food, info in p.get("liked_foods", {}).items():
            if food in food_idx:
                matrix[u, food_idx[food]] = info.get("avg_rating", 4.0)
        for food in p.get("disliked_foods", {}).keys():
            if food in food_idx:
                matrix[u, food_idx[food]] = -1.0

    t_idx  = user_idx.get(user_id)
    if t_idx is None:
        return SuccessResponse(message="User not found in matrix.", data={"recommendations": []})

    sims   = cosine_similarity(matrix[t_idx].reshape(1, -1), matrix)[0]
    sims[t_idx] = -1
    top_peers = sorted(
        [(profiles[i]["user_id"], float(sims[i])) for i in range(len(profiles)) if sims[i] > 0],
        key=lambda x: x[1], reverse=True)[:3]

    already_rated = set(target.get("liked_foods", {}).keys()) | set(target.get("disliked_foods", {}).keys())
    allergens     = target.get("allergies", [])
    food_scores: dict = defaultdict(float)

    for peer_id, sim in top_peers:
        peer = next((p for p in profiles if p["user_id"] == peer_id), None)
        if not peer: continue
        for food, info in peer.get("liked_foods", {}).items():
            if food in already_rated: continue
            if any(a in food for a in allergens): continue
            if info.get("avg_rating", 0) >= 3.5:
                food_scores[food] += sim * info.get("avg_rating", 4.0)

    recs = sorted(
        [{"food": f.title(), "score": round(s, 4)} for f, s in food_scores.items()],
        key=lambda x: x["score"], reverse=True)[:top_k]

    return SuccessResponse(
        message=f"Found {len(recs)} recommendations for {target['name']}.",
        data={"recommendations": recs, "similar_users": top_peers},
    )
