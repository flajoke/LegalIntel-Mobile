"""Three-topic intake and documents, in-process ASGI only; no live model."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import httpx

from app.api.work_schemas import WorkTurnRequest
from app.api.document_schemas import LetterDetails
from app.application.ai_service import AIService
from app.application.work_service import WorkService, minimal
from app.application.work_analysis import WorkAnalysisService
from app.domain.ai import AIError
from app.domain.cases.work import collect, fields_for
from app.infrastructure.accounts import AccountRepository
from app.infrastructure.knowledge.repository import KnowledgeRepository
from test_mvp_workflow import MESSAGE as SALARY_MESSAGE, FACTS as SALARY_FACTS


def sample(topic, rows):
    return ('. '.join(row[2] for row in rows), {"scenario": topic, "topics": [topic], "message_kind": "facts",
            "facts": [{"field": field, "value": value, "evidence": evidence} for field, value, evidence in rows]})


DISMISSAL_TEXT, DISMISSAL = sample('dismissal_dispute', [
    ('jurisdiction','russia','Я работаю в России'), ('employment_type','employment','По трудовому договору'),
    ('dismissal_stage','dismissed','Меня уже уволили'), ('dismissal_basis','discipline','Основание — прогул'),
    ('dismissal_date','2026-12-01','Уволили 1 декабря 2026'), ('order_received','yes','Приказ получил'),
    ('order_received_date','2026-12-02','Приказ получил 2 декабря 2026'),
    ('explanation_requested','no','Письменное объяснение не запрашивали'),
    ('dismissal_goal','reinstate','Хочу восстановиться на работе'),
    ('case_documents','contract,order,messages','Есть договор, приказ и переписка'),
])
OVERTIME_TEXT, OVERTIME = sample('work_conditions', [
    ('jurisdiction','russia','Работаю в России'), ('employment_type','employment','По трудовому договору'),
    ('issue_kind','overtime','Проблема с переработками'), ('overtime_initiative','employer','Работать дополнительно потребовал работодатель'),
    ('time_accounting','daily','Рабочее время учитывают по дням'), ('work_time_kind','regular','Работа была в обычные рабочие дни'),
    ('hours_period','ноябрь 2026','Считаю за ноябрь 2026'), ('scheduled_hours','160','По графику 160 часов'),
    ('actual_hours','184','Фактически отработал 184 часа'), ('overtime_consent','no','Письменного согласия не давал'),
    ('overtime_payment','none','Дополнительную работу не оплатили'), ('work_goal','pay','Хочу проверить оплату часов'),
    ('case_documents','contract,schedule,messages','Есть договор, график и переписка'),
])
TERMS_TEXT, TERMS = sample('work_conditions', [
    ('jurisdiction','russia','Работаю в России'), ('employment_type','employment','По трудовому договору'),
    ('issue_kind','terms','Спорный пункт договора'), ('disputed_term','За опоздание штраф 5000 рублей','За опоздание штраф 5000 рублей'),
    ('contract_signed','yes','Договор я уже подписал'), ('work_goal','understand','Хочу понять допустимость условия'),
    ('case_documents','contract','Есть договор'),
])


class Fixture:
    def __init__(self): self.queue = []; self.calls = []; self.contexts = []; self.blocked = False
    def ensure_configured(self):
        if self.blocked: raise AIError('test_quota', 'Model must not be called during save/select/refine', 429)
    async def generate(self, messages, schema):
        self.ensure_configured(); self.calls.append(schema.__name__)
        self.contexts.append(json.loads(messages[-1]['content']))
        if schema.__name__ == 'WorkExtraction': return schema.model_validate(self.queue.pop(0))
        if schema.__name__ == 'GroundedAnswer':
            context = json.loads(messages[-1]['content']); source = context.get('sources', context.get('supplied_sources'))[0]
            return schema.model_validate({'acknowledgement': 'Объяснение по источнику', 'explanations': [{'chunk_id': source['chunk_id'], 'quote': source['excerpt'][:80], 'explanation': 'Проверьте предусмотренные статьёй условия'}]})
        raise AssertionError('Unexpected extra model call: ' + schema.__name__)


class WorkAPITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.main import app
        from app.api.dependencies import get_work_service, get_work_analysis, get_knowledge
        self.app = app; self.temp = TemporaryDirectory()
        self.accounts = AccountRepository(Path(self.temp.name)/'accounts.sqlite3')
        self.knowledge = KnowledgeRepository(Path(self.temp.name)/'knowledge.sqlite3', Path(__file__).resolve().parents[1]/'knowledge')
        self.knowledge.rebuild(); self.model = Fixture()
        self.analysis = WorkAnalysisService(self.knowledge)
        self.service = WorkService(self.model, self.knowledge, AIService(self.model,self.knowledge), self.analysis)
        self.patches = [patch('app.api.auth.get_accounts',return_value=self.accounts), patch('app.api.account_routes.get_accounts',return_value=self.accounts)]
        for item in self.patches: item.start()
        app.dependency_overrides.update({get_work_service: lambda:self.service, get_work_analysis: lambda:self.analysis, get_knowledge:lambda:self.knowledge})
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://testserver',headers={'Origin':'http://localhost:8081'})
        registered = await self.client.post('/api/v1/auth/register',json={'username':'work_test','password':'Synthetic-password-2026','device':'native'})
        self.assertEqual(registered.status_code,200,registered.text)
        session = registered.json(); self.client.headers['Authorization']='Bearer '+session['token']; self.client.headers['X-Account-ID']=session['user']['id']

    async def asyncTearDown(self):
        await self.client.aclose(); self.app.dependency_overrides.clear()
        for item in self.patches: item.stop()
        self.temp.cleanup()

    async def turn(self, text, previous=None, action=None, cid=None):
        payload = {'conversation_id':cid or (previous or {}).get('conversation_id') or str(uuid4()), 'client_message_id':str(uuid4()),
                   'message':text, 'as_of_date':'2026-12-06', 'action':action or {'kind':'message'}}
        if previous:
            if previous.get('case'): payload['salary_state']={k:previous['case'][k] for k in ('version','description','answers','confirmed')}
            if previous.get('work_case'): payload['work_state']=minimal(previous['work_case'])
            payload['candidates']=[{k:c[k] for k in ('field','value','evidence')} for c in previous['candidates']]
            payload['routing']=previous.get('routing')
            payload['history']=[{'role':'assistant','content':previous['message']['content']}]
        response = await self.client.post('/api/v1/work/turn',json=payload)
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    async def full_case(self, text, extraction):
        self.model.queue.append(deepcopy(extraction)); self.model.blocked=False
        proposed = await self.turn(text)
        self.assertEqual(proposed['scenario'],extraction['scenario'])
        self.assertFalse((proposed['work_case'] or proposed['case'])['confirmed'])
        self.assertEqual(len(proposed['candidates']),len(extraction['facts']))
        self.model.blocked=True
        accepted = await self.turn('Сохранить сведения',proposed,{'kind':'accept'})
        self.assertTrue((accepted['work_case'] or accepted['case'])['confirmed'])
        self.assertFalse(accepted['candidates'])
        return accepted

    async def test_dismissal_overtime_and_contract_terms_reach_analysis_and_documents(self):
        for text, extraction in ((DISMISSAL_TEXT,DISMISSAL),(OVERTIME_TEXT,OVERTIME),(TERMS_TEXT,TERMS)):
            with self.subTest(scenario=extraction['scenario'],kind=extraction['facts'][2]['value']):
                accepted=await self.full_case(text,extraction); cid=accepted['conversation_id']; state=minimal(accepted['work_case'])
                analyzed=await self.client.post('/api/v1/work/analysis',json={'conversation_id':cid,'state':state})
                self.assertEqual(analyzed.status_code,200,analyzed.text)
                result=analyzed.json()['analysis']; self.assertEqual(result['requirements'],[]); self.assertTrue(result['can_prepare_letter'])
                self.assertNotIn('ТК РФ, ст. 236',{s['citation'] for s in result['sources']})
                if extraction is OVERTIME: self.assertEqual(result['hours_difference'],'24')
                for template in ('employer','labor_inspectorate'):
                    document=await self.client.post('/api/v1/work/documents/draft',json={'conversation_id':cid,'document_id':str(uuid4()),'template':template,'state':state,
                        'details':{'document_date':'2026-12-06','applicant_name':'Иванов Иван','applicant_address':'Тестовый адрес','employer_name':'ООО Тест','employer_address':'Тестовый адрес','inspectorate_name':'Инспекция труда тестового региона'}})
                    self.assertEqual(document.status_code,200,document.text)
                    for fmt in ('pdf','docx'):
                        exported=await self.client.post('/api/v1/work/documents/export',json={'document_id':document.json()['document_id'],'template':template,'format':fmt,'text':document.json()['text']})
                        self.assertEqual(exported.status_code,200,exported.text[:200])
                        if fmt=='pdf':self.assertTrue(exported.content.startswith(b'%PDF-'))
                        else:
                            with ZipFile(BytesIO(exported.content)) as file:self.assertIn('Иванов Иван',file.read('word/document.xml').decode())
        self.assertEqual(self.model.calls,['WorkExtraction']*3)

    async def test_salary_is_preserved_with_one_extraction(self):
        accepted=await self.full_case(SALARY_MESSAGE,{'scenario':'salary_delay','topics':['salary_delay'],'message_kind':'facts','facts':SALARY_FACTS})
        self.assertIsNone(accepted['work_case']);self.assertEqual(accepted['case']['answers']['expected_amount'],'45000.00')
        self.assertEqual(self.model.calls,['WorkExtraction'])

    async def test_unclear_description_and_natural_clarification_keep_original_facts(self):
        first = 'Я работаю в России. По трудовому договору. Не знаю, как разобраться с ситуацией'
        self.model.queue.append({'scenario':'unclear','topics':[],'message_kind':'facts','facts':DISMISSAL['facts'][:2]})
        unclear = await self.turn(first)
        self.assertIsNone(unclear['scenario']); self.assertIn('Что произошло',unclear['message']['content'])
        self.model.queue.append({**DISMISSAL,'facts':DISMISSAL['facts'][2:]})
        proposed = await self.turn(DISMISSAL_TEXT.split('. ',2)[2],unclear)
        self.assertIn(first,self.model.contexts[-1]['unresolved_description'])
        self.assertIn(first,proposed['work_case']['description'])
        self.assertEqual({f['field'] for f in proposed['candidates']},{f['field'] for f in DISMISSAL['facts']})
        self.model.blocked=True
        saved=await self.turn('Сохранить',proposed,{'kind':'accept'})
        self.assertTrue(saved['work_case']['confirmed']); self.assertEqual(self.model.calls,['WorkExtraction']*2)

    async def test_first_legal_question_gets_grounded_answer_without_forced_intake(self):
        for topic,text in (('work_conditions','Можно ли изменить условия трудового договора?'),('salary_delay','Какие нормы регулируют задержку зарплаты?')):
            self.model.queue.append({'scenario':topic,'topics':[topic],'message_kind':'question','facts':[]})
            result=await self.turn(text)
            self.assertEqual(result['scenario'],topic);self.assertTrue(result['sources'])
            self.assertIn('Объяснение по источнику',result['message']['content'])
            self.assertNotIn('Речь о работе в России?',result['message']['content'])
            self.assertFalse((result['work_case'] or result['case'])['confirmed'])
        self.assertEqual(self.model.calls,['WorkExtraction','GroundedAnswer']*2)

    async def test_short_answer_only_has_context_when_question_was_asked(self):
        self.model.blocked=True
        started=await self.turn('Спор об увольнении',action={'kind':'start','scenario':'dismissal_dispute'})
        answer=await self.turn('да, конечно',started)
        self.assertEqual(answer['candidates'][0]['value'],'russia');self.assertEqual(self.model.calls,[])
        self.model.blocked=False
        self.model.queue.append({'scenario':'dismissal_dispute','topics':['dismissal_dispute'],'message_kind':'other','facts':[]})
        repeated=await self.turn('да',answer)
        self.assertIsNone(self.model.contexts[-1]['current_question'])
        self.assertEqual(repeated['candidates'][0]['field'],'jurisdiction')
        self.assertEqual(repeated['work_case']['answers'],{})

    async def test_dependent_answers_clear_and_refinement_validates_dates_and_hours(self):
        old=await self.full_case(DISMISSAL_TEXT,DISMISSAL)
        payload={'conversation_id':old['conversation_id'],'state':minimal(old['work_case']),'answers':{'dismissal_basis':'voluntary'}}
        edited=await self.client.post('/api/v1/work/refine',json=payload)
        self.assertEqual(edited.status_code,200,edited.text)
        changed=edited.json()['case'];self.assertNotIn('explanation_requested',changed['answers'])
        self.assertEqual(changed['question']['field'],'pressure');self.assertFalse(changed['confirmed'])
        for patch_value in ({'actual_hours':'NaN'},{'dismissal_date':'2026-12-07'},{'explanation_requested':'yes'}):
            bad={**payload,'state':minimal(changed),'answers':patch_value}
            self.assertEqual((await self.client.post('/api/v1/work/refine',json=bad)).status_code,422)
        notified=collect(minimal(old['work_case']),patch={'dismissal_stage':'notified','dismissal_basis':'redundancy','dismissal_date':'2026-12-20'})
        self.assertNotIn('order_received',notified['answers']);self.assertNotIn('explanation_requested',notified['answers'])
        overtime=collect(scenario='work_conditions',as_of_date='2026-12-06',patch={f['field']:f['value'] for f in OVERTIME['facts']},confirm=True)
        terms=collect(minimal(overtime),patch={'issue_kind':'terms'})
        self.assertNotIn('actual_hours',terms['answers']);self.assertEqual(terms['question']['field'],'disputed_term')
        for hours in ('NaN','-1','10001','1.123'):
            with self.assertRaises(ValueError):collect(minimal(overtime),patch={'actual_hours':hours})

    async def test_all_dismissal_branches_have_resolvable_sources_and_factual_documents(self):
        from app.application.work_letters import WorkLetterService
        for stage,basis in (('pressure','voluntary'),('dismissed','agreement'),('notified','redundancy'),('dismissed','contract_end'),('dismissed','other')):
            answers={q.field:None for q in fields_for('dismissal_dispute',{'dismissal_stage':stage,'dismissal_basis':basis})}
            answers.update(jurisdiction='russia',employment_type='employment',dismissal_stage=stage,dismissal_basis=basis,dismissal_goal='understand')
            case=collect(scenario='dismissal_dispute',as_of_date='2026-12-06',patch=answers,confirm=True)
            result=self.analysis.analyze(case);ids={s['id'] for s in result['sources']}
            self.assertTrue(result['can_prepare_letter'])
            for row in result['findings']+result['next_steps']:self.assertLessEqual(set(row['source_ids']),ids)
            details=LetterDetails(document_date='2026-12-06',applicant_name='Иван Иванов',applicant_address='Адрес',employer_name='ООО Тест',employer_address='Адрес')
            draft=WorkLetterService(self.analysis).draft(case,details.model_dump(),'employer')
            if stage!='dismissed':self.assertNotIn('копии приказа и относящихся к нему документов',draft['text'])

    async def test_greeting_ambiguity_and_mixed_topic_selection_without_model_retry(self):
        greeting=await self.turn('привет');self.assertIsNone(greeting['case']);self.assertIsNone(greeting['work_case']);self.assertEqual(self.model.calls,[])
        self.model.queue.append({'scenario':'mixed','topics':['dismissal_dispute','work_conditions'],'message_kind':'facts','facts':DISMISSAL['facts']+[]})
        mixed=await self.turn(DISMISSAL_TEXT+' Также хочу разобраться с переработками')
        self.assertIsNone(mixed['case']);self.assertIsNone(mixed['work_case']);self.assertEqual(len(mixed['routing']['topics']),2)
        self.model.blocked=True
        selected=await self.turn('увольнение',mixed)
        self.assertEqual(selected['scenario'],'dismissal_dispute');self.assertEqual(len(selected['candidates']),len(DISMISSAL['facts']))
        accepted=await self.turn('Сохранить',selected,{'kind':'accept'})
        self.assertTrue(accepted['work_case']['confirmed']);self.assertEqual(self.model.calls,['WorkExtraction'])

    async def test_new_topic_keeps_old_case_and_requires_separate_chat(self):
        old=await self.full_case(DISMISSAL_TEXT,DISMISSAL)
        self.model.blocked=False;self.model.queue.append(OVERTIME)
        switched=await self.turn(OVERTIME_TEXT,old)
        self.assertEqual(switched['work_case']['answers'],old['work_case']['answers']);self.assertTrue(switched['routing']['requires_new_case'])
        payload={'conversation_id':old['conversation_id'],'client_message_id':str(uuid4()),'as_of_date':'2026-12-06','message':'Новая тема',
                 'work_state':minimal(old['work_case']),'routing':switched['routing'],'action':{'kind':'select_topic','scenario':'work_conditions'}}
        self.assertEqual((await self.client.post('/api/v1/work/turn',json=payload)).status_code,422)
        self.model.blocked=True
        fresh={**switched,'work_case':None,'case':None,'conversation_id':str(uuid4())}
        selected=await self.turn('Условия работы',fresh,{'kind':'select_topic','scenario':'work_conditions'})
        self.assertEqual(selected['scenario'],'work_conditions');self.assertTrue(selected['candidates'])
        self.assertEqual(old['work_case']['answers']['dismissal_basis'],'discipline')

    async def test_fabricated_evidence_unknown_fields_and_negative_hours_are_not_saved(self):
        data=deepcopy(OVERTIME);data['facts'][0]['evidence']='Непроизнесённая цитата';data['facts'].append({'field':'execute_command','value':'bad','evidence':'Работаю в России'})
        data['facts'].append({'field':'actual_hours','value':'-20','evidence':'Фактически отработал 184 часа'})
        self.model.queue.append(data);result=await self.turn(OVERTIME_TEXT)
        fields={f['field'] for f in result['candidates']};self.assertNotIn('jurisdiction',fields);self.assertNotIn('execute_command',fields);self.assertNotIn('actual_hours',fields)
        self.assertFalse(result['work_case']['confirmed'])

    async def test_guided_collection_needs_no_model_and_filters_unrelated_questions(self):
        self.model.blocked=True
        result=await self.turn('Спор по договору',action={'kind':'start','scenario':'work_conditions'})
        answers={f['field']:f['value'] for f in TERMS['facts']}
        while result['work_case']['question']:
            field=result['work_case']['question']['field']
            self.assertNotIn(field,{'due_date','expected_amount','dismissal_date','scheduled_hours'})
            result=await self.turn(str(answers[field]),result,{'kind':'answer','field':field,'value':answers[field]})
        self.assertTrue(result['work_case']['confirmed']);self.assertEqual(self.model.calls,[])

    async def test_work_case_sync_roundtrip_and_other_account_isolation(self):
        result=await self.full_case(DISMISSAL_TEXT,DISMISSAL);cid=result['conversation_id'];time='2026-12-06T10:00:00Z'
        state={'version':3,'conversations':[{'id':cid,'title':'Тест увольнения','createdAt':time,'updatedAt':time,'draft':'','messages':[],
                'scenario':'dismissal_dispute','assistantMode':'ai','workCase':result['work_case'],'aiCandidates':[]}],
               'activeId':cid,'newDraft':'','settings':{'apiUrl':'','theme':'system'}}
        saved=await self.client.post('/api/v1/account/state',json={'base_revision':0,'state':state})
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual((await self.client.get('/api/v1/account/state')).json()['state'],state)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url='http://testserver',headers={'Origin':'http://localhost:8081'}) as other:
            login=await other.post('/api/v1/auth/register',json={'username':'other_work','password':'Synthetic-password-2026','device':'native'})
            other.headers['Authorization']='Bearer '+login.json()['token'];other.headers['X-Account-ID']=login.json()['user']['id']
            self.assertIsNone((await other.get('/api/v1/account/state')).json()['state'])
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url='http://testserver') as guest:
            self.assertEqual((await guest.post('/api/v1/work/turn',json={})).status_code,401)

    async def test_blank_templates_and_source_integrity(self):
        for scenario in ('salary_delay','dismissal_dispute','work_conditions'):
            result=await self.client.post('/api/v1/work/documents/templates/export',json={'scenario':scenario,'template':'employer','format':'docx'})
            self.assertEqual(result.status_code,200,result.text[:200])
        case=collect(scenario='dismissal_dispute',description=DISMISSAL_TEXT,as_of_date='2026-12-06',patch={f['field']:f['value'] for f in DISMISSAL['facts']},confirm=True)
        broken=deepcopy(self.analysis.reference);broken['norms']['tk-193']['sha256']='0'*64
        result=WorkAnalysisService(self.knowledge,broken).analyze(case)
        self.assertFalse(result['can_prepare_letter']);self.assertEqual(result['status'],'needs_review')
