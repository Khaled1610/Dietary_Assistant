"""
app/models/schemas.py
---------------------
All Pydantic v2 request and response schemas for every endpoint.
"""

from __future__ import annotations
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, field_validator, model_validator
from enum import Enum


# ── Enums ────────────────────────────────────────────────────────

class CountryCode(str, Enum):
    US    = "US"
    GB    = "GB"
    IN    = "IN"
    EG    = "EG"
    OTHER = "other"

class LanguageCode(str, Enum):
    EN = "en"
    AR = "ar"
    HI = "hi"

class MealType(str, Enum):
    BREAKFAST = "breakfast"
    LUNCH     = "lunch"
    DINNER    = "dinner"
    SNACK     = "snack"
    ANY       = "any"

class MedicalCondition(str, Enum):
    DIABETES       = "diabetes"
    HYPERTENSION   = "hypertension"
    HEART_DISEASE  = "heart_disease"
    KIDNEY_DISEASE = "kidney_disease"
    OBESITY        = "obesity"
    CELIAC         = "celiac"
    IBS            = "ibs"
    NONE           = "none"

class DietaryPreference(str, Enum):
    VEGETARIAN  = "vegetarian"
    VEGAN       = "vegan"
    GLUTEN_FREE = "gluten_free"
    HALAL       = "halal"
    KOSHER      = "kosher"
    LOW_CARB    = "low_carb"
    KETO        = "keto"
    PALEO       = "paleo"
    NONE        = "none"

class ConfidenceLevel(str, Enum):
    HIGH   = "HIGH"
    MEDIUM = "MEDIUM"
    LOW    = "LOW"


# ══════════════════════════════════════════════════════════════════
# /profile  — User Profile Management
# ══════════════════════════════════════════════════════════════════

class ProfileCreateRequest(BaseModel):
    """Create a new user profile."""
    name:                str                       = Field(..., min_length=1, max_length=100, examples=["Ahmed"])
    country:             CountryCode               = Field(default=CountryCode.US, examples=["EG"])
    language:            LanguageCode              = Field(default=LanguageCode.EN, examples=["ar"])
    age:                 Optional[int]             = Field(default=None, ge=1, le=120, examples=[45])
    weight_kg:           Optional[float]           = Field(default=None, gt=0, le=500, examples=[80.0])
    height_cm:           Optional[float]           = Field(default=None, gt=0, le=300, examples=[175.0])
    medical_conditions:  List[MedicalCondition]    = Field(default_factory=list, examples=[["diabetes"]])
    dietary_preferences: List[DietaryPreference]   = Field(default_factory=list, examples=[["vegetarian"]])
    allergies:           List[str]                 = Field(default_factory=list, examples=[["peanuts"]])

    @field_validator("allergies")
    @classmethod
    def lowercase_allergies(cls, v: List[str]) -> List[str]:
        return [a.strip().lower() for a in v]


class ProfileUpdateRequest(BaseModel):
    """Partial update to an existing profile. Only provided fields are changed."""
    name:                Optional[str]                     = Field(default=None, min_length=1, max_length=100)
    country:             Optional[CountryCode]             = None
    language:            Optional[LanguageCode]            = None
    age:                 Optional[int]                     = Field(default=None, ge=1, le=120)
    weight_kg:           Optional[float]                   = Field(default=None, gt=0, le=500)
    height_cm:           Optional[float]                   = Field(default=None, gt=0, le=300)
    medical_conditions:  Optional[List[MedicalCondition]]  = None
    dietary_preferences: Optional[List[DietaryPreference]] = None
    allergies:           Optional[List[str]]               = None


class FoodRatingRequest(BaseModel):
    """Rate a food item (updates learning system)."""
    food_name:  str   = Field(..., min_length=1, max_length=100, examples=["Lentil Soup"])
    rating:     float = Field(..., ge=1.0, le=5.0, examples=[4.5])
    food_group: str   = Field(default="General", examples=["Legumes"])
    meal_type:  MealType = Field(default=MealType.ANY)


class ProfileResponse(BaseModel):
    """Full profile data returned after create/update/get."""
    user_id:             str
    name:                str
    country:             str
    language:            str
    age:                 Optional[int]
    weight_kg:           Optional[float]
    height_cm:           Optional[float]
    medical_conditions:  List[str]
    dietary_preferences: List[str]
    allergies:           List[str]
    liked_foods:         Dict[str, Any]
    disliked_foods:      Dict[str, Any]
    total_queries:       int
    preference_scores:   Dict[str, float]
    created_at:          str
    updated_at:          str

    model_config = {"from_attributes": True}


# ══════════════════════════════════════════════════════════════════
# /chat  — Main Conversation Endpoint
# ══════════════════════════════════════════════════════════════════

class ChatRequest(BaseModel):
    """Send a message to the dietary assistant."""
    user_id:   str  = Field(..., min_length=1, examples=["user_001"])
    message:   str  = Field(..., min_length=1, max_length=1000,
                            examples=["What can I eat for breakfast with diabetes?"])
    language:  Optional[LanguageCode] = Field(
        default=None,
        description="Override language detection. If not set, auto-detected from message.")

    @field_validator("message")
    @classmethod
    def strip_message(cls, v: str) -> str:
        return v.strip()


class FoodItem(BaseModel):
    """A single food item returned in a chat or meal-plan response."""
    name:         str
    name_local:   Optional[str]  = None
    country:      Optional[str]  = None
    calories:     float
    protein_g:    float
    carbs_g:      float
    fat_g:        float
    fiber_g:      float
    sodium_mg:    float
    similarity:   float
    final_score:  Optional[float] = None

    model_config = {"from_attributes": True}


class ChatResponse(BaseModel):
    """Response from the /chat endpoint."""
    user_id:            str
    message:            str
    answer:             str
    detected_language:  str
    detected_conditions: List[str]
    foods_used:         List[FoodItem]
    cf_recommendations: List[str]
    confidence_level:   ConfidenceLevel
    confidence_score:   float
    safety_tier:        str
    profile_updated:    bool
    disclaimer:         str


# ══════════════════════════════════════════════════════════════════
# /meal-plan  — Daily Meal Plan Generator
# ══════════════════════════════════════════════════════════════════

class MealPlanRequest(BaseModel):
    """Request a personalized daily meal plan."""
    user_id:          str        = Field(..., examples=["user_001"])
    days:             int        = Field(default=1, ge=1, le=7,
                                        description="Number of days to plan (1-7)",
                                        examples=[3])
    calorie_target:   Optional[int]   = Field(default=None, ge=500, le=5000,
                                              description="Daily calorie target",
                                              examples=[2000])
    include_snacks:   bool            = Field(default=True)
    country_override: Optional[CountryCode] = Field(
        default=None,
        description="Override user's country for this plan. Useful for travel.")

    @model_validator(mode="after")
    def validate_calorie_target(self) -> "MealPlanRequest":
        if self.calorie_target and self.calorie_target < 800:
            raise ValueError("Calorie target below 800 kcal/day is unsafe.")
        return self


class SingleMeal(BaseModel):
    """One meal (breakfast/lunch/dinner/snack) within a day plan."""
    meal_type:   MealType
    foods:       List[FoodItem]
    total_kcal:  float
    notes:       str


class DayPlan(BaseModel):
    """One full day within a meal plan."""
    day:         int
    date_label:  str
    meals:       List[SingleMeal]
    total_kcal:  float
    macros:      Dict[str, float]   # protein_g, carbs_g, fat_g, fiber_g


class MealPlanResponse(BaseModel):
    """Response from the /meal-plan endpoint."""
    user_id:        str
    days:           List[DayPlan]
    avg_daily_kcal: float
    notes:          str
    disclaimer:     str


# ══════════════════════════════════════════════════════════════════
# /nutrition-info  — Food Nutrition Lookup
# ══════════════════════════════════════════════════════════════════

class NutritionSearchRequest(BaseModel):
    """Search for nutrition information about a food."""
    query:        str            = Field(..., min_length=1, max_length=200,
                                        examples=["lentil soup"])
    top_k:        int            = Field(default=5, ge=1, le=20)
    country_code: Optional[CountryCode] = Field(
        default=None,
        description="Filter results to foods from a specific country.")
    vegetarian_only: bool        = Field(default=False)
    vegan_only:      bool        = Field(default=False)


class NutritionInfoResponse(BaseModel):
    """Full nutrition breakdown for one food item."""
    name:          str
    name_local:    Optional[str]
    country:       Optional[str]
    food_group:    Optional[str]
    calories:      float          = Field(description="kcal per 100g")
    protein_g:     float
    carbs_g:       float
    fat_g:         float
    fiber_g:       float
    sodium_mg:     float
    sugar_g:       float
    is_vegetarian: Optional[bool]
    is_vegan:      Optional[bool]
    is_gluten_free:Optional[bool]
    data_source:   Optional[str]
    similarity:    float          = Field(description="Relevance score to your query")


class NutritionSearchResponse(BaseModel):
    """Response from the /nutrition-info endpoint."""
    query:   str
    results: List[NutritionInfoResponse]
    count:   int


# ══════════════════════════════════════════════════════════════════
# Generic / shared schemas
# ══════════════════════════════════════════════════════════════════

class HealthResponse(BaseModel):
    status:  str
    version: str
    models:  Dict[str, str]

class ErrorResponse(BaseModel):
    error:   str
    detail:  Optional[str] = None
    code:    int

class SuccessResponse(BaseModel):
    message: str
    data:    Optional[Dict[str, Any]] = None
