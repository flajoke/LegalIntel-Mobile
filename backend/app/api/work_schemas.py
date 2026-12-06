from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.schemas import (StrictModel, AnswerValue, AssistantMessageOut, ContextMessageIn, CorpusStatus, LegalSource,
                             SalaryCaseOut, SalaryStateIn, SourceExcerpt, QuestionOut as SalaryQuestion, CaseProgress, CaseSummaryRow as SummaryItem)
from app.api.document_schemas import LetterDetails, TemplateId
from app.domain.work_ai import WorkFact, TopicId


class WorkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WorkStateIn(StrictModel):
    version: Literal[1] = 1
    scenario: Literal["dismissal_dispute", "work_conditions"]
    description: str = Field(default="", max_length=4000)
    as_of_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    answers: dict[str, AnswerValue] = Field(default_factory=dict, max_length=24)
    confirmed: bool = False


class WorkCaseOut(WorkStateIn):
    status: Literal["collecting", "review", "complete", "outside_scope"]
    question: SalaryQuestion | None
    fields: list[SalaryQuestion]
    progress: CaseProgress
    summary: list[SummaryItem]
    notices: list[str]
    sources: list[SourceExcerpt]
    corpus: CorpusStatus


class WorkCandidate(WorkFact):
    label: str
    display_value: str
    previous_value: str | None


class RoutingState(StrictModel):
    topics: list[TopicId] = Field(max_length=3)
    description: str = Field(max_length=8000)
    facts: list[WorkFact] = Field(default_factory=list, max_length=24)
    requires_new_case: bool = False
    outside_scope: bool = False


class WorkAction(StrictModel):
    kind: Literal["message", "accept", "dismiss", "confirm", "start", "answer", "edit", "select_topic", "dismiss_routing"]
    scenario: TopicId | None = None
    field: str | None = Field(default=None, max_length=40)
    value: AnswerValue = None


class WorkTurnRequest(WorkInput):
    conversation_id: UUID
    client_message_id: UUID
    message: str = Field(min_length=1, max_length=4000)
    salary_state: SalaryStateIn | None = None
    work_state: WorkStateIn | None = None
    candidates: list[WorkFact] = Field(default_factory=list, max_length=24)
    routing: RoutingState | None = None
    action: WorkAction = Field(default_factory=lambda: WorkAction(kind="message"))
    as_of_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    history: list[ContextMessageIn] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def valid_context(self):
        if self.salary_state and self.work_state: raise ValueError("Один чат содержит одну активную ситуацию")
        if sum(len(m.content) for m in self.history) > 10000: raise ValueError("История запроса слишком длинная")
        if self.action.kind in {"answer", "edit"} and not self.action.field: raise ValueError("Укажите поле ответа")
        if self.action.kind not in {"answer", "edit"} and (self.action.field is not None or self.action.value is not None): raise ValueError("Это действие не принимает ответ на поле")
        if self.action.kind in {"start", "select_topic"} and self.action.scenario is None: raise ValueError("Выберите тему")
        return self


class WorkTurnResponse(StrictModel):
    conversation_id: UUID
    client_message_id: UUID
    message: AssistantMessageOut
    mode: Literal["ai", "guided"] = "ai"
    case: SalaryCaseOut | None = None
    work_case: WorkCaseOut | None = None
    scenario: TopicId | None = None
    routing: RoutingState | None = None
    candidates: list[WorkCandidate]
    sources: list[SourceExcerpt]
    prompt_version: str
    request_id: str


class WorkAnalysisRequest(WorkInput):
    conversation_id: UUID
    state: WorkStateIn


class WorkRefineRequest(WorkAnalysisRequest):
    answers: dict[str, AnswerValue] = Field(default_factory=dict, max_length=24)


class WorkFinding(StrictModel):
    id: str
    title: str
    text: str
    source_ids: list[str]


class WorkAnalysis(StrictModel):
    scenario: TopicId
    status: Literal["needs_facts", "ready", "needs_review", "outside_scope"]
    title: str
    summary: str
    requirements: list[SalaryQuestion]
    findings: list[WorkFinding]
    next_steps: list[WorkFinding]
    sources: list[LegalSource]
    corpus: CorpusStatus
    hours_difference: str | None = None
    can_prepare_letter: bool
    limitations: list[str]


class WorkAnalysisResponse(StrictModel):
    conversation_id: UUID
    analysis: WorkAnalysis
    request_id: str


class WorkRefineResponse(WorkAnalysisResponse):
    case: WorkCaseOut


class WorkDocumentRequest(WorkAnalysisRequest):
    document_id: UUID
    template: TemplateId
    details: LetterDetails


class WorkBlankRequest(WorkInput):
    scenario: TopicId
    template: TemplateId
    format: Literal["pdf", "docx"]
