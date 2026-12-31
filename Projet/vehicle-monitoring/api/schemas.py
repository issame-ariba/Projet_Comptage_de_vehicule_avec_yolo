"""Ce que l'API reçoit et rend."""
from pydantic import BaseModel, Field


class HealthOut(BaseModel):
    status: str
    model_loaded: bool


class AnalysisOut(BaseModel):
    analysis_id: int
    status: str
    frames_processed: int
    total: int
    by_class: dict[str, int]


class QuestionIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class AnswerOut(BaseModel):
    reponse: str
    mode: str
    sources: list[str]
    avertissements: list[str]


class MessageIn(BaseModel):
    message: str = Field(min_length=5, max_length=1000)
