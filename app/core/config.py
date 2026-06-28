"""
app/core/config.py
------------------
Central configuration for the Dietary Assistant API.
All settings are read from environment variables with sensible defaults.
"""

from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # ── App metadata ──────────────────────────────────────────────
    APP_NAME:        str = "AI Dietary Assistant API"
    APP_VERSION:     str = "1.0.0"
    APP_DESCRIPTION: str = (
        "A personalized, multilingual dietary recommendation API powered by RAG, "
        "collaborative filtering, and medical-aware nutrition guidelines."
    )
    DEBUG: bool = False

    # ── USDA API ──────────────────────────────────────────────────
    USDA_API_KEY:  str = "3X3f3ccFM1NSOiplmj4C4etL8EtIYZwG7h8iQ7Db"
    USDA_BASE_URL: str = "https://api.nal.usda.gov/fdc/v1"

    # ── Storage paths ─────────────────────────────────────────────
    PROFILES_DIR:   str = "./user_profiles"
    CHROMA_DB_PATH: str = "./dietary_chroma_db"

    # ── ML models ────────────────────────────────────────────────
    EMBED_MODEL_NAME: str = "all-MiniLM-L6-v2"
    LLM_MODEL_NAME:   str = "google/flan-t5-base"
    LLM_MAX_TOKENS:   int = 250

    # ── ChromaDB collection names ─────────────────────────────────
    NUTRITION_COLLECTION:   str = "nutrition_db"
    MEDICAL_COLLECTION:     str = "medical_guidelines"
    MULTICOUNTRY_COLLECTION:str = "multicountry_foods"

    # ── Rate limiting & pagination ────────────────────────────────
    MAX_CHAT_HISTORY:   int = 20
    MAX_MEAL_PLAN_DAYS: int = 7
    DEFAULT_TOP_K:      int = 5

    # ── Safety ───────────────────────────────────────────────────
    DISCLAIMER_EN: str = (
        "\n\n⚠️ NOTICE: This is for educational purposes only and does not constitute "
        "medical advice. Always consult your healthcare provider before making "
        "dietary changes, especially if you have a medical condition."
    )
    DISCLAIMER_AR: str = (
        "\n\n⚠️ تنبيه: هذه المعلومات لأغراض تعليمية فقط ولا تُشكّل نصيحة طبية. "
        "استشر طبيبك قبل إجراء أي تغييرات غذائية."
    )
    DISCLAIMER_HI: str = (
        "\n\n⚠️ सूचना: यह जानकारी केवल शैक्षिक उद्देश्यों के लिए है। "
        "कोई भी आहार परिवर्तन करने से पहले अपने चिकित्सक से परामर्श करें।"
    )

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    return Settings()
