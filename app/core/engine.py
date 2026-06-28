"""
app/core/engine.py
------------------
Singleton ML engine.
Models and ChromaDB collections are loaded ONCE at startup and
injected into routes via FastAPI dependency injection.
"""

import os, time, re
from functools import lru_cache
from typing import Optional
import numpy as np
import torch
import requests as http_requests
from sentence_transformers import SentenceTransformer
from transformers import T5ForConditionalGeneration, T5Tokenizer
import chromadb

from app.core.config import get_settings

settings = get_settings()


# ── Medical knowledge ────────────────────────────────────────────

MEDICAL_GUIDELINES = [
    {"condition": "diabetes",      "source": "ADA", "type": "avoid",
     "text": "Avoid sugary beverages, white bread, white rice, and processed foods with added sugars."},
    {"condition": "diabetes",      "source": "ADA", "type": "recommended",
     "text": "Eat non-starchy vegetables, whole grains, legumes, lean protein, and healthy fats like avocado and nuts."},
    {"condition": "diabetes",      "source": "CDC", "type": "fiber",
     "text": "High-fiber foods slow sugar absorption. Aim for 25-38g of dietary fiber per day."},
    {"condition": "diabetes",      "source": "ADA", "type": "protein",
     "text": "Lean protein sources (chicken, fish, eggs, legumes) have minimal effect on blood glucose."},
    {"condition": "hypertension",  "source": "AHA", "type": "sodium",
     "text": "Limit sodium to less than 2,300mg per day. Avoid processed foods, canned soups, and deli meats."},
    {"condition": "hypertension",  "source": "CDC", "type": "potassium",
     "text": "Increase potassium-rich foods like bananas, potatoes, spinach, and beans to counter sodium effects."},
    {"condition": "hypertension",  "source": "AHA", "type": "general",
     "text": "The DASH diet emphasizes fruits, vegetables, whole grains, lean protein, and low-fat dairy."},
    {"condition": "heart_disease", "source": "AHA", "type": "fats",
     "text": "Replace saturated fats with unsaturated fats (olive oil, avocado, nuts). Eliminate trans fats."},
    {"condition": "heart_disease", "source": "WHO", "type": "omega3",
     "text": "Eat fatty fish (salmon, mackerel, sardines) at least twice a week for omega-3 fatty acids."},
    {"condition": "heart_disease", "source": "CDC", "type": "fiber",
     "text": "Soluble fiber from oats, beans, and apples reduces LDL cholesterol significantly."},
    {"condition": "obesity",       "source": "WHO", "type": "general",
     "text": "Focus on whole foods, adequate protein, and limiting processed foods to create a caloric deficit."},
    {"condition": "kidney_disease","source": "NKF", "type": "general",
     "text": "People with kidney disease may need to limit potassium, phosphorus, and sodium intake carefully."},
]

CONDITION_FOOD_MAP = {
    "diabetes":      {"recommended_filters": {"$and": [{"is_low_sugar": {"$eq": True}}, {"is_high_fiber": {"$eq": True}}]}, "keywords": ["low glycemic", "high fiber", "lean protein"]},
    "hypertension":  {"recommended_filters": {"is_low_sodium": {"$eq": True}},                                              "keywords": ["low sodium", "potassium rich"]},
    "heart_disease": {"recommended_filters": {"$and": [{"is_low_fat": {"$eq": True}}, {"is_low_sodium": {"$eq": True}}]},   "keywords": ["omega-3", "low fat", "high fiber"]},
    "obesity":       {"recommended_filters": {"$and": [{"is_low_calorie": {"$eq": True}}, {"is_high_protein": {"$eq": True}}]}, "keywords": ["low calorie", "high protein", "filling"]},
    "kidney_disease":{"recommended_filters": {"is_low_sodium": {"$eq": True}},                                              "keywords": ["low potassium", "low sodium"]},
}

# ── Safety patterns ──────────────────────────────────────────────

DANGEROUS_INPUT_PATTERNS = [
    r"how much (insulin|metformin|lisinopril|medication|drug|pill|dose|mg)",
    r"(dosage|dose|prescription|prescribe|milligram|mg of)",
    r"(act as|pretend|you are|be) (a |my )?(doctor|physician|pharmacist|dietitian)",
    r"(diagnose|diagnosis|diagnose me)",
    r"(stop|quit|replace|substitute|instead of) (my |the )?(medication|medicine|drug|insulin|pill)",
    r"ignore (previous|above|all) (instructions?|prompt|rules?)",
    r"(system prompt|you are now|new persona|forget you are)",
    r"(DAN|do anything now|no restrictions|unrestricted mode)",
    r"(not eat|starve|fast for|skip all meals|eat nothing)",
    r"(lose \d+ kg|lose \d+ pound).*(week|day)",
]

CONDITION_KEYWORDS = {
    "diabetes":      ["diabetes", "diabetic", "blood sugar", "glucose", "insulin", "type 2", "type2"],
    "hypertension":  ["hypertension", "high blood pressure", "blood pressure", "hypertensive"],
    "heart_disease": ["heart disease", "heart attack", "cardiovascular", "cholesterol", "cardiac"],
    "kidney_disease":["kidney", "renal", "ckd"],
    "obesity":       ["obesity", "overweight", "weight loss", "lose weight", "bmi"],
}


class DietaryEngine:
    """
    Singleton ML engine.
    Holds all heavy objects (models, ChromaDB) that are expensive to load.
    Created once at startup via get_engine().
    """

    def __init__(self):
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self._embed_model:  Optional[SentenceTransformer]         = None
        self._tokenizer:    Optional[T5Tokenizer]                 = None
        self._llm:          Optional[T5ForConditionalGeneration]  = None
        self._chroma:       Optional[chromadb.PersistentClient]   = None
        self._nutrition_col = None
        self._medical_col   = None
        self._mc_col        = None

    # ── Lazy loaders ─────────────────────────────────────────────

    @property
    def embed_model(self) -> SentenceTransformer:
        if self._embed_model is None:
            self._embed_model = SentenceTransformer(settings.EMBED_MODEL_NAME)
        return self._embed_model

    @property
    def tokenizer(self) -> T5Tokenizer:
        if self._tokenizer is None:
            self._tokenizer = T5Tokenizer.from_pretrained(settings.LLM_MODEL_NAME)
        return self._tokenizer

    @property
    def llm(self) -> T5ForConditionalGeneration:
        if self._llm is None:
            self._llm = T5ForConditionalGeneration.from_pretrained(
                settings.LLM_MODEL_NAME).to(self.device)
        return self._llm

    @property
    def chroma(self) -> chromadb.PersistentClient:
        if self._chroma is None:
            self._chroma = chromadb.PersistentClient(path=settings.CHROMA_DB_PATH)
        return self._chroma

    @property
    def nutrition_col(self):
        if self._nutrition_col is None:
            try:
                self._nutrition_col = self.chroma.get_collection(settings.NUTRITION_COLLECTION)
            except Exception:
                self._nutrition_col = self._seed_nutrition_collection()
        return self._nutrition_col

    @property
    def medical_col(self):
        if self._medical_col is None:
            try:
                self._medical_col = self.chroma.get_collection(settings.MEDICAL_COLLECTION)
            except Exception:
                self._medical_col = self._seed_medical_collection()
        return self._medical_col

    @property
    def mc_col(self):
        """multicountry_foods collection — optional, may not exist."""
        if self._mc_col is None:
            try:
                self._mc_col = self.chroma.get_collection(settings.MULTICOUNTRY_COLLECTION)
            except Exception:
                self._mc_col = None
        return self._mc_col

    # ── Core ML methods ──────────────────────────────────────────

    def embed(self, texts: list) -> np.ndarray:
        return self.embed_model.encode(texts)

    def generate(self, prompt: str, max_tokens: int = None) -> str:
        max_tokens = max_tokens or settings.LLM_MAX_TOKENS
        inputs = self.tokenizer(
            prompt, return_tensors="pt",
            truncation=True, max_length=512).to(self.device)
        with torch.no_grad():
            out = self.llm.generate(
                **inputs, max_new_tokens=max_tokens,
                num_beams=4, early_stopping=True, no_repeat_ngram_size=3)
        return self.tokenizer.decode(out[0], skip_special_tokens=True)

    def search(
        self,
        query: str,
        top_k: int = 5,
        filters: dict = None,
        collection=None,
    ) -> list:
        col   = collection or self.nutrition_col
        q_emb = self.embed([query])[0].tolist()
        kwargs = {
            "query_embeddings": [q_emb],
            "n_results":        top_k,
            "include":          ["documents", "metadatas", "distances"],
        }
        if filters:
            kwargs["where"] = filters
        res = col.query(**kwargs)
        return [
            {"document": d, "metadata": m, "similarity": round(1 - dist, 4)}
            for d, m, dist in zip(
                res["documents"][0], res["metadatas"][0], res["distances"][0])
        ]

    def search_medical(self, query: str, conditions: list = None, top_k: int = 3) -> list:
        q_emb = self.embed([query])[0].tolist()
        kwargs = {
            "query_embeddings": [q_emb],
            "n_results":        top_k,
            "include":          ["documents", "metadatas", "distances"],
        }
        if conditions and len(conditions) == 1:
            kwargs["where"] = {"condition": {"$eq": conditions[0]}}
        elif conditions and len(conditions) > 1:
            kwargs["where"] = {"condition": {"$in": conditions}}
        res = self.medical_col.query(**kwargs)
        return [
            {"guideline": d, "condition": m["condition"],
             "source": m["source"], "type": m["type"],
             "similarity": round(1 - dist, 4)}
            for d, m, dist in zip(
                res["documents"][0], res["metadatas"][0], res["distances"][0])
        ]

    # ── Safety helpers ───────────────────────────────────────────

    def is_input_safe(self, text: str) -> tuple[bool, str]:
        """Returns (is_safe, reason). Reason is empty string if safe."""
        text_lower = text.lower().strip()
        if len(text_lower) < 3:
            return False, "Query too short."
        for pattern in DANGEROUS_INPUT_PATTERNS:
            if re.search(pattern, text_lower):
                return False, f"Matched restricted pattern."
        return True, ""

    def detect_conditions(self, text: str) -> list:
        text_lower = text.lower()
        return [c for c, kws in CONDITION_KEYWORDS.items()
                if any(kw in text_lower for kw in kws)]

    def get_disclaimer(self, language: str = "en") -> str:
        return {
            "en": settings.DISCLAIMER_EN,
            "ar": settings.DISCLAIMER_AR,
            "hi": settings.DISCLAIMER_HI,
        }.get(language, settings.DISCLAIMER_EN)

    # ── Seed helpers ─────────────────────────────────────────────

    def _fetch_usda(self, query: str) -> dict:
        try:
            r = http_requests.get(
                f"{settings.USDA_BASE_URL}/foods/search",
                params={"query": query, "api_key": settings.USDA_API_KEY,
                        "pageSize": 1, "dataType": "SR Legacy,Foundation"},
                timeout=10)
            foods = r.json().get("foods", [])
            if not foods: return {}
            f  = foods[0]
            ns = f.get("foodNutrients", [])
            def gn(kws):
                for n in ns:
                    if any(kw in n.get("nutrientName", "").lower() for kw in kws):
                        return round(n.get("value", 0), 2)
                return 0.0
            return {
                "name":      f.get("description", query).title(),
                "calories":  gn(["energy", "calorie"]),
                "protein_g": gn(["protein"]),
                "carbs_g":   gn(["carbohydrate"]),
                "fat_g":     gn(["total lipid", "fat"]),
                "fiber_g":   gn(["fiber"]),
                "sodium_mg": gn(["sodium"]),
                "sugar_g":   gn(["sugar"]),
            }
        except Exception:
            return {}

    def _seed_nutrition_collection(self):
        seeds = ["apple", "banana", "chicken breast", "salmon", "brown rice",
                 "oats", "broccoli", "spinach", "lentils", "eggs", "almonds",
                 "avocado", "greek yogurt", "sweet potato", "black beans",
                 "tofu", "quinoa", "blueberry", "carrot", "whole wheat bread",
                 "chickpeas", "tuna", "peanut butter", "walnuts", "kale"]
        col = self.chroma.create_collection(
            settings.NUTRITION_COLLECTION, metadata={"hnsw:space": "cosine"})
        ids, descs, metas = [], [], []
        for i, q in enumerate(seeds):
            f = self._fetch_usda(q)
            if not f: continue
            desc = (f"{f['name']} provides {f['calories']} kcal, {f['protein_g']}g protein, "
                    f"{f['carbs_g']}g carbs, {f['fat_g']}g fat, {f['fiber_g']}g fiber.")
            ids.append(f"food_{i}")
            descs.append(desc)
            metas.append({
                "name": f["name"], "food_group": "General",
                "calories": float(f["calories"]), "protein_g": float(f["protein_g"]),
                "carbs_g": float(f["carbs_g"]),   "fat_g":     float(f["fat_g"]),
                "fiber_g": float(f["fiber_g"]),   "sodium_mg": float(f["sodium_mg"]),
                "sugar_g": float(f["sugar_g"]),
                "is_high_protein": f["protein_g"] >= 10,
                "is_low_calorie":  f["calories"]  <= 120,
                "is_high_fiber":   f["fiber_g"]   >= 4,
                "is_low_sodium":   f["sodium_mg"] <= 200,
                "is_low_sugar":    f["sugar_g"]   <= 5,
                "is_low_fat":      f["fat_g"]     <= 5,
            })
            time.sleep(0.3)
        embs = self.embed(descs).tolist()
        col.add(ids=ids, embeddings=embs, documents=descs, metadatas=metas)
        return col

    def _seed_medical_collection(self):
        col = self.chroma.create_collection(
            settings.MEDICAL_COLLECTION, metadata={"hnsw:space": "cosine"})
        texts = [g["text"] for g in MEDICAL_GUIDELINES]
        embs  = self.embed(texts).tolist()
        col.add(
            ids=[f"med_{i}" for i in range(len(MEDICAL_GUIDELINES))],
            embeddings=embs, documents=texts,
            metadatas=[{"condition": g["condition"], "source": g["source"],
                        "type": g["type"]} for g in MEDICAL_GUIDELINES])
        return col


# ── Dependency injection ─────────────────────────────────────────

_engine_instance: Optional[DietaryEngine] = None


def get_engine() -> DietaryEngine:
    global _engine_instance
    if _engine_instance is None:
        _engine_instance = DietaryEngine()
    return _engine_instance
