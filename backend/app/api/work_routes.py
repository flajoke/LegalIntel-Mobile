import asyncio
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.api.auth import current_user
from app.api.dependencies import get_work_service, get_work_analysis
from app.api.document_routes import document_export
from app.api.document_schemas import DocumentDraftResponse, DocumentExportRequest
from app.api.work_schemas import (WorkTurnRequest, WorkTurnResponse, WorkAnalysisRequest, WorkAnalysisResponse,
                                  WorkRefineRequest, WorkRefineResponse, WorkDocumentRequest, WorkBlankRequest)
from app.application.work_letters import WorkLetterService, blank_work_letter
from app.core.config import get_settings
from app.domain.cases.salary_delay import CaseInputError
from app.domain.ai import AIError
from app.domain.cases.work import collect
from app.domain.letters import blank_template
from app.infrastructure.documents.exporter import export_document, MIME

router = APIRouter(prefix="/api/v1/work", tags=["employment"], dependencies=[Depends(current_user)])


@router.post("/turn", response_model=WorkTurnResponse)
async def work_turn(payload: WorkTurnRequest, request: Request, service=Depends(get_work_service)):
    try:
        result = await asyncio.wait_for(service.turn(payload), timeout=get_settings().ai_timeout_seconds * 2 + 10)
    except CaseInputError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TimeoutError: raise AIError("ai_turn_timeout", "Обработка заняла слишком много времени — повторите запрос", 504) from None
    return {**result, "request_id": request.state.request_id}


@router.post("/analysis", response_model=WorkAnalysisResponse)
def work_analysis(payload: WorkAnalysisRequest, request: Request, service=Depends(get_work_analysis)):
    try: result = service.analyze(payload.state.model_dump())
    except CaseInputError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"conversation_id": payload.conversation_id, "analysis": result, "request_id": request.state.request_id}


@router.post("/refine", response_model=WorkRefineResponse)
def work_refine(payload: WorkRefineRequest, request: Request, service=Depends(get_work_analysis)):
    try:
        case = collect(payload.state.model_dump(), patch=payload.answers, confirm=True)
        result = service.analyze(case)
    except CaseInputError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"conversation_id": payload.conversation_id, "case": service.decorate(case), "analysis": result, "request_id": request.state.request_id}


@router.post("/documents/draft", response_model=DocumentDraftResponse)
def work_document(payload: WorkDocumentRequest, request: Request, service=Depends(get_work_analysis)):
    try: result = WorkLetterService(service).draft(payload.state.model_dump(), payload.details.model_dump(), payload.template)
    except CaseInputError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**result, "conversation_id": payload.conversation_id, "document_id": payload.document_id, "template": payload.template, "request_id": request.state.request_id}


@router.post("/documents/export", response_class=Response)
def work_export(payload: DocumentExportRequest): return document_export(payload)


@router.post("/documents/templates/export", response_class=Response)
def work_blank(payload: WorkBlankRequest):
    text = blank_template(payload.template) if payload.scenario == "salary_delay" else blank_work_letter(payload.scenario, payload.template)
    content = export_document(text, payload.format)
    return Response(content, media_type=MIME[payload.format], headers={"Content-Disposition": f'attachment; filename="legalintel-{payload.scenario}-{payload.template}.{payload.format}"', "X-Content-Type-Options": "nosniff"})
