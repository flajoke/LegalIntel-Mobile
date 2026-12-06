"""Salary MVP acceptance through in-process ASGI: no listening server or real LLM."""
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from app.application.ai_service import AIService
from app.application.analysis_service import AnalysisService
from app.application.letter_service import LetterService
from app.api.document_schemas import LetterDetails
from app.domain.ai import AIError
from app.infrastructure.accounts import AccountRepository
from app.infrastructure.knowledge.repository import KnowledgeRepository

try:
    import httpx
except ImportError:
    httpx = None

MESSAGE = (
    'Я работаю в России по трудовому договору в ООО «Тест» и продолжаю работать. '
    'Задержали аванс за первую половину ноября 2026 года. '
    'Начислено 45 000 рублей к получению после удержаний. '
    'По трудовому договору срок выплаты — 20 ноября 2026 года. '
    'На 6 декабря 2026 года ничего по этой выплате не получил. '
    'Есть трудовой договор, расчётный листок и банковская выписка. '
    'К работодателю ещё не обращался. Помоги разобраться.'
)
FACTS = [
    {"field": "jurisdiction", "value": "russia", "evidence": "работаю в России"},
    {"field": "employment_type", "value": "employment", "evidence": "по трудовому договору"},
    {"field": "work_status", "value": "working", "evidence": "продолжаю работать"},
    {"field": "payment_type", "value": "salary", "evidence": "аванс"},
    {"field": "period", "value": "первая половина ноября 2026", "evidence": "за первую половину ноября 2026 года"},
    {"field": "expected_amount", "value": "45000.00", "evidence": "45 000 рублей к получению после удержаний"},
    {"field": "amount_basis", "value": "accrued", "evidence": "Начислено 45 000 рублей к получению после удержаний"},
    {"field": "due_date", "value": "2026-11-20", "evidence": "20 ноября 2026 года"},
    {"field": "due_source", "value": "contract", "evidence": "По трудовому договору срок выплаты"},
    {"field": "payment_status", "value": "none", "evidence": "ничего по этой выплате не получил"},
    {"field": "documents", "value": "contract,payslip,bank", "evidence": "трудовой договор, расчётный листок и банковская выписка"},
    {"field": "employer_contact", "value": "no", "evidence": "К работодателю ещё не обращался"},
]
OPTIONS = {"deadline_mode": "already_adjusted", "amount_basis": "accrued", "payment_history_complete": False, "payments": []}


def state(**changes):
    answers = {fact["field"]: fact["value"] for fact in FACTS}
    answers.update(as_of_date="2026-12-06", **changes)
    return {"version": 1, "description": MESSAGE, "confirmed": True, "answers": answers}


class ScenarioModel:
    def __init__(self): self.calls = []; self.blocked = False
    def ensure_configured(self):
        if self.blocked: raise AIError("ai_provider_limit", "Повторите через 1 мин. 30 сек.", 429, retry_after=90)
    async def generate(self, messages, schema):
        self.ensure_configured()
        self.calls.append(schema.__name__)
        if schema.__name__ != "Extraction": raise AssertionError("A fact collection turn must not spend an extra generation")
        content = json.loads(messages[-1]["content"])
        if content["latest_message"] != MESSAGE: raise AssertionError("Unexpected scenario input")
        return schema.model_validate({"intent": "salary_delay", "message_kind": "facts", "facts": FACTS})


class LiveScenarioModel(ScenarioModel):
    """Explicitly enabled probe, hard capped at two real calls and never retried."""
    def __init__(self):
        super().__init__()
        from app.core.config import get_settings
        from app.infrastructure.llm.gateway import LLMGateway
        self.gateway = LLMGateway(get_settings())

    def ensure_configured(self):
        super().ensure_configured()
        self.gateway.ensure_configured()

    async def generate(self, messages, schema):
        self.ensure_configured()
        if len(self.calls) >= 2:
            raise AIError("probe_budget", "The two-call live probe budget is exhausted")
        self.calls.append(schema.__name__)
        return await self.gateway.generate(messages, schema)


@unittest.skipIf(httpx is None, "Install requirements-dev.txt; these tests never open a port")
class MVPWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.main import app
        from app.api.dependencies import get_ai_service, get_analysis_service, get_knowledge, get_letter_service
        self.app = app
        self.temp = TemporaryDirectory()
        self.accounts = AccountRepository(Path(self.temp.name)/"accounts.sqlite3")
        knowledge = KnowledgeRepository(Path(self.temp.name)/"knowledge.sqlite3", Path(__file__).resolve().parents[1]/"knowledge")
        knowledge.rebuild()
        self.knowledge = knowledge
        self.model = ScenarioModel()
        analysis = AnalysisService(knowledge)
        ai = AIService(self.model, knowledge)
        letters = LetterService(analysis)
        self.patches = [patch("app.api.auth.get_accounts", return_value=self.accounts), patch("app.api.account_routes.get_accounts", return_value=self.accounts)]
        for item in self.patches: item.start()
        app.dependency_overrides.update({get_ai_service: lambda: ai, get_analysis_service: lambda: analysis,
                                         get_letter_service: lambda: letters, get_knowledge: lambda: knowledge})
        self.clients = []
        self.client = self.new_client()
        result = await self.client.post("/api/v1/auth/register", json={"username": "mvp_scenario", "password": "Synthetic-password-2026", "device": "native"})
        self.assertEqual(result.status_code, 200, result.text)
        self.authorize(self.client, result.json())

    def new_client(self):
        value = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://testserver", headers={"Origin": "http://localhost:8081"})
        self.clients.append(value)
        return value

    def authorize(self, client, session):
        client.headers["Authorization"] = "Bearer " + session["token"]
        client.headers["X-Account-ID"] = session["user"]["id"]

    async def asyncTearDown(self):
        for client in self.clients: await client.aclose()
        self.app.dependency_overrides.clear()
        for item in self.patches: item.stop()
        self.temp.cleanup()

    async def ai_turn(self, cid, message, case=None, candidates=(), action="message"):
        minimal = {key: case[key] for key in ("version", "description", "answers", "confirmed")} if case else None
        return await self.client.post("/api/v1/ai/turn", json={"conversation_id": cid, "client_message_id": str(uuid4()),
            "message": message, "state": minimal, "candidates": [{key: f[key] for key in ("field", "value", "evidence")} for f in candidates],
            "action": action, "history": [], "as_of_date": "2026-12-06"})

    async def test_one_large_message_to_analysis_export_and_second_login(self):
        await self.positive_workflow()

    async def positive_workflow(self):
        cid = str(uuid4())
        first = await self.ai_turn(cid, MESSAGE)
        self.assertEqual(first.status_code, 200, first.text)
        proposed = first.json()
        self.assertEqual(len(proposed["candidates"]), len(FACTS))
        actual = {item["field"]: item["value"] for item in proposed["candidates"]}
        for fact in FACTS:
            if fact["field"] != "period": self.assertEqual(actual.get(fact["field"]), fact["value"], fact["field"])
        self.assertIn("ноябр", actual["period"].lower())
        self.assertIn("2026", actual["period"])
        self.assertEqual(proposed["case"]["answers"], {"as_of_date": "2026-12-06"})
        self.assertNotIn("Речь о работе в России?", proposed["message"]["content"])
        # A quota outage after extraction cannot block saving/confirmation or documents.
        self.model.blocked = True
        accepted = await self.ai_turn(cid, "Сохранить сведения", proposed["case"], proposed["candidates"], "accept")
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(accepted.json()["case"]["status"], "complete")
        case = accepted.json()["case"]
        self.assertTrue(case["confirmed"])
        self.assertEqual(case["metrics"]["delay_days"], 16)
        self.assertEqual(self.model.calls, ["Extraction"])
        minimal = {key: case[key] for key in ("version", "description", "answers", "confirmed")}
        analysis = await self.client.post("/api/v1/salary-delay/analysis", json={"conversation_id": cid, "state": minimal, "options": OPTIONS})
        self.assertEqual(analysis.status_code, 200, analysis.text)
        result = analysis.json()["analysis"]
        self.assertEqual(result["status"], "possible_delay")
        self.assertEqual(result["remaining_amount"], "45000.00")
        self.assertEqual(result["compensation"]["amount"], "672.00")
        self.assertIn("tk-236", {s["id"] for s in result["sources"]})
        fingerprint = json.dumps({"version": case["version"], "description": case["description"], "confirmed": case["confirmed"],
                                  "answers": dict(sorted(case["answers"].items()))}, ensure_ascii=False, separators=(",", ":"))
        details = LetterDetails(document_date="2026-12-06", applicant_name="Иванов Иван Иванович", applicant_address="Тестоград, ул. Примерная, д. 1",
            employer_name="ООО «Тест»", employer_address="Тестоград, ул. Учебная, д. 2", inspectorate_name="Инспекция труда в тестовом регионе").model_dump()
        drafts = []
        for template in ("employer", "labor_inspectorate"):
            did = str(uuid4())
            draft = await self.client.post("/api/v1/salary-delay/documents/draft", json={"conversation_id": cid, "document_id": did,
                "template": template, "state": minimal, "analysis_options": OPTIONS, "details": details})
            self.assertEqual(draft.status_code, 200, draft.text)
            document = draft.json()
            self.assertFalse(document["missing"])
            self.assertIn("45 000,00", document["text"])
            edited = document["text"] + "\nПрошу предоставить письменный ответ."
            for fmt in ("pdf", "docx"):
                exported = await self.client.post("/api/v1/salary-delay/documents/export", json={"document_id": did,
                    "template": template, "format": fmt, "text": edited, "reviewed": True})
                self.assertEqual(exported.status_code, 200)
                if fmt == "pdf": self.assertTrue(exported.content.startswith(b"%PDF-"))
                else:
                    with ZipFile(BytesIO(exported.content)) as file:
                        self.assertIn("Прошу предоставить письменный ответ.", file.read("word/document.xml").decode())
            drafts.append({"id": did, "template": template, "templateVersion": document["template_version"], "title": document["title"],
                "text": edited, "details": details, "caseFingerprint": fingerprint, "createdAt": document["created_at"], "updatedAt": document["created_at"],
                "reviewed": True, "warnings": document["warnings"], "sources": document["sources"]})
        messages = []
        for response, content, action in ((proposed, MESSAGE, "message"), (accepted.json(), "Сохранить сведения", "accept")):
            message = response["message"]
            messages.extend([
                {"id": response["client_message_id"], "role": "user", "content": content, "createdAt": message["created_at"], "status": "sent", "aiAction": action},
                {"id": message["id"], "role": "assistant", "content": message["content"], "createdAt": message["created_at"], "status": "sent", "mode": "ai", "inReplyTo": response["client_message_id"], "sources": response["sources"]},
            ])
        saved = {"version": 3, "conversations": [{"id": cid, "title": "Проверка задержки выплаты", "createdAt": "2026-12-06T10:00:00Z", "updatedAt": "2026-12-06T10:00:00Z", "draft": "", "messages": messages,
            "scenario": "salary_delay", "assistantMode": "ai", "salaryCase": case, "aiCandidates": [], "documentDrafts": drafts,
            "salaryAnalysis": {"caseFingerprint": fingerprint, "options": OPTIONS}}], "activeId": cid, "newDraft": "", "settings": {"apiUrl": "", "theme": "system"}}
        stored = await self.client.post("/api/v1/account/state", json={"base_revision": 0, "state": saved})
        self.assertEqual(stored.status_code, 200, stored.text)
        second = self.new_client()
        login = await second.post("/api/v1/auth/login", json={"username": "mvp_scenario", "password": "Synthetic-password-2026", "device": "native"})
        self.assertEqual(login.status_code, 200)
        self.authorize(second, login.json())
        restored = await second.get("/api/v1/account/state")
        self.assertEqual(restored.json()["state"], saved)
        self.assertEqual(self.model.calls, ["Extraction"])
        return cid, case

    @unittest.skipUnless(os.environ.get("LEGALINTEL_RUN_LIVE_AI_TESTS") == "1", "Real Groq calls require an explicit opt-in; max two calls")
    async def test_real_groq_large_message_and_correction(self):
        from app.api.dependencies import get_ai_service
        self.model = LiveScenarioModel()
        service = AIService(self.model, self.knowledge)
        self.app.dependency_overrides[get_ai_service] = lambda: service
        cid, case = await self.positive_workflow()
        self.model.blocked = False
        correction = await self.ai_turn(cid, "Поправка: начислено 47 000 рублей к получению после удержаний", case)
        self.assertEqual(correction.status_code, 200, correction.text)
        proposed = correction.json()
        self.assertEqual(proposed["case"]["answers"]["expected_amount"], "45000.00")
        self.assertEqual({item["field"]: item["value"] for item in proposed["candidates"]}, {"expected_amount": "47000.00"})
        self.model.blocked = True
        accepted = await self.ai_turn(cid, "Сохранить сведения", proposed["case"], proposed["candidates"], "accept")
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(accepted.json()["case"]["answers"]["expected_amount"], "47000.00")
        case = accepted.json()["case"]
        self.assertTrue(case["confirmed"])
        minimal = {key: case[key] for key in ("version", "description", "answers", "confirmed")}
        analysis = await self.client.post("/api/v1/salary-delay/analysis", json={"conversation_id": cid, "state": minimal, "options": OPTIONS})
        self.assertEqual(analysis.status_code, 200, analysis.text)
        self.assertEqual(analysis.json()["analysis"]["compensation"]["amount"], "701.87")
        self.assertEqual(self.model.calls, ["Extraction", "Extraction"])

    async def test_partial_and_full_payment_and_unknowns_are_not_confused(self):
        for changes, options, expected in (
            ({"payment_status": "partial", "received_amount": "10000.00", "last_payment_date": "2026-11-25"},
             {**OPTIONS, "payment_history_complete": True, "payments": [{"date": "2026-11-25", "amount": "10000.00"}]}, ("possible_delay", "35000.00", "569.33")),
            ({"payment_status": "full", "received_amount": "45000.00", "last_payment_date": "2026-11-25"},
             {**OPTIONS, "payment_history_complete": True, "payments": [{"date": "2026-11-25", "amount": "45000.00"}]}, ("paid_late", "0.00", "210.00")),
        ):
            with self.subTest(changes=changes):
                response = await self.client.post("/api/v1/salary-delay/analysis", json={"conversation_id": str(uuid4()), "state": state(**changes), "options": options})
                self.assertEqual(response.status_code, 200, response.text)
                value = response.json()["analysis"]
                self.assertEqual((value["status"], value["remaining_amount"], value["compensation"]["amount"]), expected)
        response = await self.client.post("/api/v1/salary-delay/analysis", json={"conversation_id": str(uuid4()), "state": state(due_date=None, expected_amount=None), "options": OPTIONS})
        value = response.json()["analysis"]
        self.assertIsNone(value["deadline"]["delay_days"])
        self.assertIsNone(value["compensation"]["amount"])

    async def test_provider_retry_time_reaches_client(self):
        self.model.blocked = True
        result = await self.ai_turn(str(uuid4()), MESSAGE)
        self.assertEqual(result.status_code, 429)
        self.assertEqual(result.headers.get("retry-after"), "90")
        self.assertEqual(result.json()["error"]["code"], "ai_provider_limit")

    async def test_last_guided_answer_opens_analysis_without_another_confirmation(self):
        value = state()
        value['confirmed'] = False
        value['answers'].pop('employer_contact')
        response = await self.client.post('/api/v1/salary-delay/turn', json={
            'conversation_id': str(uuid4()), 'client_message_id': str(uuid4()), 'message': 'Ещё нет',
            'state': value, 'action': {'kind': 'answer', 'field': 'employer_contact', 'value': 'no'},
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['case']['status'], 'complete')
        self.assertTrue(response.json()['case']['confirmed'])

    async def test_missing_document_fields_are_rejected_before_a_draft_is_created(self):
        path = '/api/v1/salary-delay/documents/draft'
        base = {'conversation_id': str(uuid4()), 'document_id': str(uuid4()), 'template': 'employer',
                'state': state(), 'analysis_options': OPTIONS, 'details': LetterDetails(document_date='2026-12-06').model_dump()}
        response = await self.client.post(path, json=base)
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn('ФИО заявителя', response.json()['error']['message'])
        self.assertNotIn('text', response.json())
        details = LetterDetails(document_date='2026-12-06', applicant_name='Иванов Иван', applicant_address='Тестовый адрес',
                                employer_name='ООО Тест', employer_address='Тестовый адрес').model_dump()
        response = await self.client.post(path, json={**base, 'details': details})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['missing'], [])
        self.assertNotIn('[Укажите', response.json()['text'])

    async def test_targeted_refinement_recalculates_and_retains_confirmed_case(self):
        cid = str(uuid4())
        original = state()
        original['answers'].pop('amount_basis')  # Case saved by the previous app version.
        base = {'conversation_id': cid, 'state': original}
        response = await self.client.post('/api/v1/salary-delay/analysis', json=base)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual({r['id'] for r in response.json()['analysis']['requirements']}, {'deadline', 'amount_basis'})
        response = await self.client.post('/api/v1/salary-delay/analysis/refine', json={**base, 'options': OPTIONS, 'confirm': True})
        self.assertEqual(response.status_code, 200, response.text)
        value = response.json()
        self.assertTrue(value['case']['confirmed'])
        self.assertEqual(value['case']['answers']['deadline_mode'], 'already_adjusted')
        self.assertEqual(value['analysis']['requirements'], [])
        self.assertEqual(value['analysis']['compensation']['amount'], '672.00')
        saved = {key: value['case'][key] for key in ('version', 'description', 'answers', 'confirmed')}
        restored = await self.client.post('/api/v1/salary-delay/analysis', json={**base, 'state': saved})
        self.assertEqual(restored.json()['analysis']['compensation']['amount'], '672.00')
        self.assertEqual(self.model.calls, [])

    async def test_document_route_requires_analysis_and_explains_a_future_deadline(self):
        cid = str(uuid4())
        values = LetterDetails(document_date='2026-12-06', applicant_name='Иванов Иван', applicant_address='Тестовый адрес',
                               employer_name='ООО Тест', employer_address='Тестовый адрес').model_dump()
        base = {'conversation_id': cid, 'document_id': str(uuid4()), 'template': 'employer', 'details': values}
        for changes, options in (({}, {}), ({'due_date': None}, OPTIONS), ({'due_date': '2026-12-07'}, OPTIONS)):
            response = await self.client.post('/api/v1/salary-delay/documents/draft', json={**base, 'state': state(**changes), 'analysis_options': options})
            self.assertEqual(response.status_code, 422, response.text)
        response = await self.client.post('/api/v1/salary-delay/analysis', json={'conversation_id': cid, 'state': state(due_date='2026-12-07'), 'options': OPTIONS})
        self.assertEqual(response.status_code, 200, response.text)
        value = response.json()['analysis']
        self.assertEqual(value['title'], 'Дата выплаты ещё не наступила')
        self.assertEqual(value['compensation']['amount'], '0.00')
        self.assertEqual(value['deadline']['delay_days'], 0)
        self.assertEqual(self.model.calls, [])

    async def test_partial_payment_and_both_settlement_branches_reach_documents(self):
        cases = (
            ({'payment_status': 'partial', 'received_amount': '10000.00', 'last_payment_date': '2026-11-25'},
             {**OPTIONS, 'payment_history_complete': True, 'payments': [{'date': '2026-11-25', 'amount': '10000.00'}]}, '569.33', 'Получено: 10 000,00'),
            ({'work_status': 'dismissed', 'payment_type': 'settlement', 'dismissal_date': '2026-11-20', 'worked_last_day': 'yes'},
             OPTIONS, '672.00', 'расчёт при увольнении'),
            ({'work_status': 'dismissed', 'payment_type': 'settlement', 'dismissal_date': '2026-11-20', 'worked_last_day': 'no',
              'settlement_requested': 'yes', 'settlement_request_date': '2026-11-23', 'due_date': None},
             {**OPTIONS, 'deadline_mode': 'federal_five_day'}, '504.00', 'расчёт при увольнении'),
        )
        details = LetterDetails(document_date='2026-12-06', applicant_name='Иванов Иван', applicant_address='Тестовый адрес',
                                employer_name='ООО Тест', employer_address='Тестовый адрес').model_dump()
        for changes, options, compensation, expected_text in cases:
            with self.subTest(changes=changes):
                cid = str(uuid4())
                value = state(**changes)
                analyzed = await self.client.post('/api/v1/salary-delay/analysis', json={'conversation_id': cid, 'state': value, 'options': options})
                self.assertEqual(analyzed.status_code, 200, analyzed.text)
                self.assertEqual(analyzed.json()['analysis']['requirements'], [])
                self.assertEqual(analyzed.json()['analysis']['compensation']['amount'], compensation)
                draft = await self.client.post('/api/v1/salary-delay/documents/draft', json={'conversation_id': cid, 'document_id': str(uuid4()),
                    'template': 'employer', 'state': value, 'analysis_options': options, 'details': details})
                self.assertEqual(draft.status_code, 200, draft.text)
                self.assertIn(expected_text, draft.json()['text'])
        self.assertEqual(self.model.calls, [])

    async def test_missing_date_refinement_and_unknown_field_validation(self):
        base = {'conversation_id': str(uuid4()), 'state': state(due_date=None)}
        response = await self.client.post('/api/v1/salary-delay/analysis', json=base)
        self.assertIn('due_date', {r['field'] for r in response.json()['analysis']['requirements']})
        payload = {**base, 'options': OPTIONS, 'answers': {'due_date': '20.11.2026', 'due_source': 'contract'}, 'confirm': True}
        response = await self.client.post('/api/v1/salary-delay/analysis/refine', json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['analysis']['compensation']['amount'], '672.00')
        for invalid in ({'due_date': '31.11.2026'}, {'arbitrary': 'value'}, {'due_source': 'x' * 4001}):
            result = await self.client.post('/api/v1/salary-delay/analysis/refine', json={**payload, 'answers': invalid})
            self.assertEqual(result.status_code, 422)
        guest = self.new_client()
        self.assertEqual((await guest.post('/api/v1/salary-delay/analysis/refine', json=payload)).status_code, 401)

    async def test_blank_templates_need_no_case_or_personal_data(self):
        path = '/api/v1/salary-delay/documents/templates/export'
        for template in ('employer', 'labor_inspectorate'):
            for fmt in ('pdf', 'docx'):
                response = await self.client.post(path, json={'template': template, 'format': fmt})
                self.assertEqual(response.status_code, 200, response.text[:200])
                self.assertEqual(response.headers['x-content-type-options'], 'nosniff')
                if fmt == 'pdf':
                    self.assertTrue(response.content.startswith(b'%PDF-'))
                else:
                    with ZipFile(BytesIO(response.content)) as file:
                        xml = file.read('word/document.xml').decode()
                    self.assertIn('____________________', xml)
                    self.assertIn('Не является утверждённой государственной формой', xml)
                    self.assertNotIn('45 000', xml)
        self.assertEqual((await self.client.post(path, json={'template': 'employer', 'format': 'docx', 'text': 'untrusted'})).status_code, 422)
        self.assertEqual((await self.new_client().post(path, json={'template': 'employer', 'format': 'docx'})).status_code, 401)

    async def test_requirements_do_not_request_unneeded_history_or_rewrite_unsupported_dates(self):
        paid = state(payment_status='full', received_amount='45000.00', last_payment_date='2026-11-20')
        base = {'conversation_id': str(uuid4()), 'options': OPTIONS}
        response = await self.client.post('/api/v1/salary-delay/analysis', json={**base, 'state': paid})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['analysis']['requirements'], [])
        self.assertEqual(response.json()['analysis']['compensation']['amount'], '0.00')
        response = await self.client.post('/api/v1/salary-delay/analysis', json={**base, 'state': state(due_date='2025-12-25')})
        self.assertEqual(response.status_code, 200, response.text)
        requirements = response.json()['analysis']['requirements']
        self.assertEqual([(r['id'], r['kind']) for r in requirements], [('reference', 'reference')])
