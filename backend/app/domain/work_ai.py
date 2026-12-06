from typing import Literal
from pydantic import Field
from app.domain.ai import StructuredModel

TopicId = Literal["salary_delay", "dismissal_dispute", "work_conditions"]


class WorkFact(StructuredModel):
    field: str = Field(min_length=1, max_length=40)
    value: str | None = Field(max_length=1000)
    evidence: str = Field(min_length=1, max_length=500)


class WorkExtraction(StructuredModel):
    scenario: Literal["salary_delay", "dismissal_dispute", "work_conditions", "unclear", "mixed", "outside_scope"]
    topics: list[TopicId] = Field(max_length=3)
    message_kind: Literal["facts", "question", "greeting", "other"]
    facts: list[WorkFact] = Field(max_length=24)
