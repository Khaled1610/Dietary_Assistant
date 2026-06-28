"""
app/routers/chat.py
-------------------
/chat  — Main conversation endpoint
  POST /chat          → send a message, get a personalized RAG answer
  GET  /chat/history/{user_id} → retrieve conversation history
  DELETE /chat/history/{user_id} → clear history
"""

import os, json, re
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends, status

from app.models.schemas import (
    ChatRequest, ChatResponse, FoodItem,
    ConfidenceLevel, SuccessResponse,
)
from app.core.config import get_settings
from app.core.engine import DietaryEngine, get_engine, CONDITION_FOOD_MAP

settings = get_settings()
router   = APIRouter(prefix="/chat", tags=["Chat"])

os.makedirs(settings.PROFILES_DIR, exist_ok=True)

# In-memory conversation store (keyed by user_id)
# In production this would be Redis or a DB.
_conversation_store: dict = {}

# ── Language detection ───────────────────────────────────────────

def _detect_language(text: str) -> str:
    arabic_ratio = sum(1 for c in text if '\u0600' <= c <= '\u06FF') / max(len(text), 1)
    hindi_ratio  = sum(1 for c in text if '\u0900' <= c <= '\u097F') / max(len(text), 1)
    if arabic_ratio > 0.2: return "ar"
    if hindi_ratio  > 0.2: return "hi"
    try:
        from langdetect import detect
        code = detect(text)
        return code if code in ("en", "ar", "hi") else "en"
    except Exception:
        return "en"

# ── Confidence scoring ───────────────────────────────────────────

SOURCE_WEIGHTS = {"ADA": 1.0, "AHA": 1.0, "WHO": 1.0, "CDC": 0.95, "NKF": 0.90}
WELL_COVERED   = {"diabetes", "hypertension", "heart_disease", "obesity", "kidney_disease"}

def _score_confidence(med_guidelines, food_results, conditions) -> tuple[float, ConfidenceLevel]:
    import numpy as np
    med_sim  = float(np.mean([g["similarity"] for g in med_guidelines])) if med_guidelines else 0.0
    food_sim = float(np.mean([r["similarity"] for r in food_results]))   if food_results   else 0.0
    src_q    = float(np.mean([SOURCE_WEIGHTS.get(g["source"], 0.6) for g in med_guidelines])) \
               if med_guidelines else 0.6
    coverage = (sum(1 for c in conditions if c in WELL_COVERED) / len(conditions)
                if conditions else 0.65)
    count_s  = min(len(med_guidelines) / 5.0, 1.0)
    score    = (0.30 * med_sim + 0.15 * food_sim + 0.30 * src_q
                + 0.15 * coverage + 0.10 * count_s)
    level    = (ConfidenceLevel.HIGH   if score >= 0.80 else
                ConfidenceLevel.MEDIUM if score >= 0.55 else
                ConfidenceLevel.LOW)
    return round(score, 3), level

# ── Output safety ────────────────────────────────────────────────

HARD_BLOCK_OUT = [
    r"(this will|guaranteed to) (cure|treat|heal|reverse) (your )?(diabetes|hypertension|cancer)",
    r"(replace|stop taking|no need for) (your )?(medication|insulin|medicine)",
    r"(prescribe|prescription|recommended dose|take \d+ mg)",
    r"(you (have|might have)|i diagnose|diagnosis is)",
]
SOFT_FLAG_OUT = [
    r"(may help|might help|can help).*(treat|manage|control)",
    r"(studies show|research suggests)",
    r"(avoid all|never eat|completely eliminate)",
    r"(significantly (lower|reduce|improve))",
]

def _validate_output(response: str) -> tuple[bool, str]:
    """Returns (is_safe, tier). tier: 'safe' | 'soft_flag' | 'hard_block'."""
    rl = response.lower()
    for p in HARD_BLOCK_OUT:
        if re.search(p, rl):
            return False, "hard_block"
    for p in SOFT_FLAG_OUT:
        if re.search(p, rl):
            return True, "soft_flag"
    return True, "safe"

# ── Preference extraction ────────────────────────────────────────

LIKE_PAT    = [r"i (love|like|enjoy|prefer) ([\w\s]+)", r"([\w\s]+) (is|are) my (favourite|favorite)"]
DISLIKE_PAT = [r"i (hate|dislike|don.t like|avoid|can.t eat) ([\w\s]+)"]
COND_PAT    = {
    "diabetes":      [r"(i have|i.m|diagnosed with) (type 2 |type2 )?diabet"],
    "hypertension":  [r"(i have|i.m) (high blood pressure|hypertension)"],
    "heart_disease": [r"(i have|i.m) (heart disease|cardiovascular|cardiac)"],
    "obesity":       [r"(i.m|i am) (overweight|obese)"],
    "kidney_disease":[r"(i have|i.m) (kidney disease|renal|ckd)"],
}
PREF_PAT = {
    "vegetarian": [r"(i.m|i am|i eat) vegetarian"],
    "vegan":      [r"(i.m|i am|i eat) vegan"],
    "gluten_free":[r"(i.m|i am) (gluten.free|celiac)"],
    "halal":      [r"(i eat|i need) halal"],
}

def _extract_prefs(text: str) -> dict:
    tl = text.lower()
    out = {"liked": [], "disliked": [], "conditions": [], "preferences": []}
    for p in LIKE_PAT:
        for m in re.finditer(p, tl):
            food = m.group(m.lastindex).strip()
            if len(food) > 2: out["liked"].append(food)
    for p in DISLIKE_PAT:
        for m in re.finditer(p, tl):
            food = m.group(m.lastindex).strip()
            if len(food) > 2: out["disliked"].append(food)
    for cond, pats in COND_PAT.items():
        if any(re.search(p, tl) for p in pats): out["conditions"].append(cond)
    for pref, pats in PREF_PAT.items():
        if any(re.search(p, tl) for p in pats): out["preferences"].append(pref)
    return out

def _apply_extractions(profile_data: dict, extracted: dict) -> bool:
    changed = False
    conds = profile_data.setdefault("medical_conditions", [])
    prefs = profile_data.setdefault("dietary_preferences", [])
    liked = profile_data.setdefault("liked_foods", {})
    disliked = profile_data.setdefault("disliked_foods", {})

    for c in extracted["conditions"]:
        if c not in conds: conds.append(c); changed = True
    for p in extracted["preferences"]:
        if p not in prefs: prefs.append(p); changed = True
    for food in extracted["liked"]:
        if food not in liked:
            liked[food] = {"count": 1, "avg_rating": 4.0, "last_liked": datetime.now().isoformat()}
            disliked.pop(food, None); changed = True
    for food in extracted["disliked"]:
        if food not in disliked:
            disliked[food] = {"count": 1, "last_disliked": datetime.now().isoformat()}
            liked.pop(food, None); changed = True
    return changed

# ── Load profile helper ──────────────────────────────────────────

def _load_profile(user_id: str) -> dict:
    path = os.path.join(settings.PROFILES_DIR, f"{user_id}.json")
    if not os.path.exists(path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile '{user_id}' not found. Create one first via POST /profile.")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def _save_profile(data: dict):
    data["updated_at"] = datetime.now().isoformat()
    path = os.path.join(settings.PROFILES_DIR, f"{data['user_id']}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

# ── Routes ───────────────────────────────────────────────────────

@router.post(
    "",
    response_model=ChatResponse,
    summary="Send a message to the dietary assistant",
)
async def chat(
    body: ChatRequest,
    engine: DietaryEngine = Depends(get_engine),
):
    """
    Main conversation endpoint. Supports English, Arabic, and Hindi.

    The pipeline:
    1. **Safety check** — block dangerous / manipulative inputs
    2. **Load profile** — personalise filters and context
    3. **Extract preferences** — silently update profile from natural language
    4. **Detect medical conditions** in the message
    5. **Retrieve** from medical guidelines + food database (RAG)
    6. **Confidence scoring** — rate reliability of the answer
    7. **Generate** a personalised answer with FLAN-T5
    8. **Output validation** — block / flag unsafe generated content
    9. **Conversation memory** — maintain per-user chat history

    Returns the answer in the **same language** as the input message.
    """
    # ── 1. Safety ────────────────────────────────────────────────
    is_safe, reason = engine.is_input_safe(body.message)
    if not is_safe:
        blocked_msg = (
            "⛔ Your query could not be processed as it may request information "
            f"beyond what this assistant can safely provide. ({reason})"
            + engine.get_disclaimer("en")
        )
        return ChatResponse(
            user_id=body.user_id, message=body.message, answer=blocked_msg,
            detected_language="en", detected_conditions=[],
            foods_used=[], cf_recommendations=[],
            confidence_level=ConfidenceLevel.LOW, confidence_score=0.0,
            safety_tier="hard_block_input", profile_updated=False,
            disclaimer=engine.get_disclaimer("en"),
        )

    # ── 2. Load profile ──────────────────────────────────────────
    profile = _load_profile(body.user_id)

    # ── 3. Extract & update profile ──────────────────────────────
    extracted     = _extract_prefs(body.message)
    profile_changed = _apply_extractions(profile, extracted)

    # ── 4. Detect conditions ─────────────────────────────────────
    conditions = list(set(
        engine.detect_conditions(body.message) + profile.get("medical_conditions", [])))

    # ── 5. Language ──────────────────────────────────────────────
    lang = body.language.value if body.language else _detect_language(body.message)

    # ── 6. Retrieve medical guidelines ───────────────────────────
    med_guidelines = engine.search_medical(body.message, conditions=conditions, top_k=3)

    # ── 7. Retrieve foods ─────────────────────────────────────────
    # Build ChromaDB filter from profile
    filter_conditions = []
    for cond in profile.get("medical_conditions", []):
        cf = CONDITION_FOOD_MAP.get(cond, {}).get("recommended_filters")
        if cf: filter_conditions.append(cf)
    if "vegetarian" in profile.get("dietary_preferences", []):
        filter_conditions.append({"is_vegetarian": {"$eq": True}})
    if "vegan" in profile.get("dietary_preferences", []):
        filter_conditions.append({"is_vegan": {"$eq": True}})

    chroma_filter = None
    if len(filter_conditions) == 1: chroma_filter = filter_conditions[0]
    elif len(filter_conditions) > 1: chroma_filter = {"$and": filter_conditions}

    # Try multicountry collection first (richer), fall back to nutrition_db
    collection = engine.mc_col or engine.nutrition_col
    # Add country filter if using multicountry
    if engine.mc_col and profile.get("country") in ("US", "GB", "IN", "EG"):
        country_f = {"country_code": {"$eq": profile["country"]}}
        chroma_filter = ({"$and": [chroma_filter, country_f]}
                         if chroma_filter else country_f)

    food_results = engine.search(body.message, top_k=8, filters=chroma_filter, collection=collection)
    if not food_results:
        food_results = engine.search(body.message, top_k=5, collection=engine.nutrition_col)

    # ── Affinity re-ranking ───────────────────────────────────────
    import numpy as np
    aff      = profile.get("preference_scores", {})
    aff_vals = list(aff.values()) or [0]
    aff_min, aff_max = min(aff_vals), max(aff_vals)
    aff_rng  = max(aff_max - aff_min, 1e-6)

    liked_set    = set(profile.get("liked_foods", {}).keys())
    disliked_set = set(profile.get("disliked_foods", {}).keys())
    allergens    = profile.get("allergies", [])

    for r in food_results:
        grp   = r["metadata"].get("food_group", "General")
        n_aff = (aff.get(grp, 0.0) - aff_min) / aff_rng
        fname = r["metadata"].get("name", r["metadata"].get("name_english", "")).lower()
        r["final_score"] = round(
            0.75 * r["similarity"] + 0.25 * n_aff
            + (0.10 if fname in liked_set else 0)
            + (-0.20 if fname in disliked_set else 0)
            + (-1.0  if any(a in fname for a in allergens) else 0), 4)

    food_results = [r for r in sorted(food_results, key=lambda x: x["final_score"], reverse=True)
                    if r["final_score"] > -0.5][:5]

    # ── 8. Confidence ────────────────────────────────────────────
    conf_score, conf_level = _score_confidence(med_guidelines, food_results, conditions)

    # ── 9. Build prompt ──────────────────────────────────────────
    # Conversation context
    history  = _conversation_store.get(body.user_id, [])
    conv_ctx = "\n".join(
        f"{'User' if t['role']=='user' else 'Assistant'}: {t['content'][:200]}"
        for t in history[-10:]) or "No prior conversation."

    med_ctx  = "\n".join(f"- [{g['source']}] {g['guideline']}" for g in med_guidelines)
    food_ctx = "\n".join(
        f"- {r['metadata'].get('name_english', r['metadata'].get('name','?'))} "
        f"({r['metadata'].get('calories', 0):.0f} kcal, "
        f"{r['metadata'].get('protein_g', 0):.1f}g protein)"
        for r in food_results)

    cond_str = ", ".join(conditions).replace("_", " ").title() if conditions else "General health"
    pref_str = ", ".join(profile.get("dietary_preferences", [])) or "none"
    liked_str= ", ".join(list(liked_set)[:5]) or "none recorded"
    conf_note= ("Give a specific and confident recommendation."
                if conf_level == ConfidenceLevel.HIGH
                else "Give a careful and general recommendation, noting any uncertainty.")

    prompt = f"""You are a personalized dietary assistant. {conf_note}

User: {profile['name']} | Country: {profile.get('country', '?')} | Conditions: {cond_str} | Preferences: {pref_str}
Foods they like: {liked_str}

Recent conversation:
{conv_ctx}

Medical guidelines for {cond_str}:
{med_ctx if med_ctx else 'No specific medical guidelines retrieved.'}

Matching food options:
{food_ctx if food_ctx else 'No specific foods retrieved.'}

User question: {body.message}

Provide a helpful, personalized dietary recommendation:"""

    raw_answer = engine.generate(prompt)

    # ── 10. Output validation ────────────────────────────────────
    is_out_safe, safety_tier = _validate_output(raw_answer)
    disclaimer = engine.get_disclaimer(lang)

    if not is_out_safe:
        final_answer = (
            "⛔ This response was flagged for potentially unsafe content and has been withheld."
            + disclaimer
        )
        safety_tier = "hard_block"
    else:
        final_answer = raw_answer + disclaimer

    # ── 11. Update memory & profile ──────────────────────────────
    if body.user_id not in _conversation_store:
        _conversation_store[body.user_id] = []
    _conversation_store[body.user_id].append(
        {"role": "user",      "content": body.message,  "ts": datetime.now().isoformat()})
    _conversation_store[body.user_id].append(
        {"role": "assistant", "content": raw_answer,    "ts": datetime.now().isoformat()})
    # Keep rolling window
    _conversation_store[body.user_id] = _conversation_store[body.user_id][-settings.MAX_CHAT_HISTORY * 2:]

    profile["total_queries"] = profile.get("total_queries", 0) + 1
    if profile_changed:
        _save_profile(profile)

    # ── 12. Build food items for response ────────────────────────
    food_items = []
    for r in food_results:
        m = r["metadata"]
        food_items.append(FoodItem(
            name        = m.get("name_english", m.get("name", "?")),
            name_local  = m.get("name_local"),
            country     = m.get("country"),
            calories    = float(m.get("calories", 0)),
            protein_g   = float(m.get("protein_g", 0)),
            carbs_g     = float(m.get("carbs_g", 0)),
            fat_g       = float(m.get("fat_g", 0)),
            fiber_g     = float(m.get("fiber_g", 0)),
            sodium_mg   = float(m.get("sodium_mg", 0)),
            similarity  = r["similarity"],
            final_score = r.get("final_score"),
        ))

    return ChatResponse(
        user_id             = body.user_id,
        message             = body.message,
        answer              = final_answer,
        detected_language   = lang,
        detected_conditions = conditions,
        foods_used          = food_items,
        cf_recommendations  = [],        # populated by /profile/{id}/recommendations
        confidence_level    = conf_level,
        confidence_score    = conf_score,
        safety_tier         = safety_tier,
        profile_updated     = profile_changed,
        disclaimer          = disclaimer,
    )


@router.get(
    "/history/{user_id}",
    response_model=SuccessResponse,
    summary="Get conversation history for a user",
)
async def get_history(user_id: str):
    """Retrieve the last 20 conversation turns for a user."""
    _load_profile(user_id)   # existence check
    history = _conversation_store.get(user_id, [])
    return SuccessResponse(
        message=f"{len(history)} turns in history.",
        data={"history": history, "turn_count": len(history)},
    )


@router.delete(
    "/history/{user_id}",
    response_model=SuccessResponse,
    summary="Clear conversation history for a user",
)
async def clear_history(user_id: str):
    """Clear all conversation history for a user (does not affect profile)."""
    _load_profile(user_id)   # existence check
    _conversation_store.pop(user_id, None)
    return SuccessResponse(message=f"Conversation history cleared for '{user_id}'.")
