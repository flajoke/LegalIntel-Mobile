import { isCandidate, type AICandidate } from './ai';
import { isCorpus, isExcerpt, isQuestion, isSalaryCase, isSource, record, type CorpusStatus, type LegalSource, type SalaryCase, type SalaryQuestion, type SourceExcerpt } from './salary';

export type TopicId = 'salary_delay' | 'dismissal_dispute' | 'work_conditions';
export const topicTitles: Record<TopicId, string> = { salary_delay: 'Задержка зарплаты', dismissal_dispute: 'Споры по увольнению', work_conditions: 'Условия труда и переработки' };
export const isTopic = (v: unknown): v is TopicId => ['salary_delay', 'dismissal_dispute', 'work_conditions'].includes(String(v));
export type WorkFact = { field: string; value: string | null; evidence: string };
export type WorkRouting = { topics: TopicId[]; description: string; facts: WorkFact[]; requires_new_case: boolean; outside_scope: boolean };
export type WorkAction = { kind: 'message' | 'accept' | 'dismiss' | 'confirm' | 'start' | 'answer' | 'edit' | 'select_topic' | 'dismiss_routing'; scenario?: TopicId; field?: string; value?: string | null };
export type WorkCase = {
  version: 1; scenario: 'dismissal_dispute' | 'work_conditions'; description: string; as_of_date: string;
  answers: Record<string, string | null>; confirmed: boolean; status: 'collecting' | 'review' | 'complete' | 'outside_scope';
  question: SalaryQuestion | null; fields: SalaryQuestion[]; progress: { answered: number; total: number };
  summary: { field: string; label: string; value: string }[]; notices: string[]; sources: SourceExcerpt[]; corpus: CorpusStatus;
};
export type WorkResult = {
  conversation_id: string; client_message_id: string; mode: 'ai' | 'guided'; request_id: string; prompt_version: string;
  message: { id: string; role: 'assistant'; content: string; created_at: string };
  case: SalaryCase | null; work_case: WorkCase | null; scenario: TopicId | null; routing: WorkRouting | null;
  candidates: AICandidate[]; sources: SourceExcerpt[];
};
export type WorkFinding = { id: string; title: string; text: string; source_ids: string[] };
export type WorkAnalysis = {
  scenario: TopicId; status: 'needs_facts' | 'ready' | 'needs_review' | 'outside_scope'; title: string; summary: string;
  requirements: SalaryQuestion[]; findings: WorkFinding[]; next_steps: WorkFinding[]; sources: LegalSource[];
  corpus: CorpusStatus; hours_difference: string | null; can_prepare_letter: boolean; limitations: string[];
};
const texts = (v: unknown): v is string[] => Array.isArray(v) && v.every(x => typeof x === 'string');
const iso = (v: unknown) => typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v);
export const workState = (v: WorkCase) => ({ version: v.version, scenario: v.scenario, description: v.description, as_of_date: v.as_of_date, answers: v.answers, confirmed: v.confirmed });
export function isWorkRouting(v: unknown): v is WorkRouting {
  return record(v) && Array.isArray(v.topics) && v.topics.length <= 3 && v.topics.every(isTopic)
    && typeof v.description === 'string' && v.description.length <= 8000 && typeof v.requires_new_case === 'boolean' && typeof v.outside_scope === 'boolean'
    && Array.isArray(v.facts) && v.facts.length <= 24 && v.facts.every(f => record(f) && typeof f.field === 'string' && typeof f.evidence === 'string' && (f.value === null || typeof f.value === 'string'));
}
export function isWorkAction(v: unknown): v is WorkAction {
  return record(v) && ['message','accept','dismiss','confirm','start','answer','edit','select_topic','dismiss_routing'].includes(String(v.kind))
    && (v.scenario === undefined || isTopic(v.scenario)) && (v.field === undefined || typeof v.field === 'string')
    && (v.value === undefined || v.value === null || typeof v.value === 'string');
}
export function isWorkCase(v: unknown): v is WorkCase {
  return record(v) && v.version === 1 && ['dismissal_dispute','work_conditions'].includes(String(v.scenario))
    && typeof v.description === 'string' && v.description.length <= 4000 && iso(v.as_of_date)
    && record(v.answers) && Object.keys(v.answers).length <= 24 && Object.values(v.answers).every(x => x === null || typeof x === 'string')
    && typeof v.confirmed === 'boolean' && ['collecting','review','complete','outside_scope'].includes(String(v.status))
    && (v.question === null || isQuestion(v.question)) && Array.isArray(v.fields) && v.fields.every(isQuestion)
    && record(v.progress) && Number.isInteger(v.progress.answered) && Number.isInteger(v.progress.total)
    && Array.isArray(v.summary) && v.summary.every(x => record(x) && ['field','label','value'].every(k => typeof x[k] === 'string'))
    && texts(v.notices) && Array.isArray(v.sources) && v.sources.every(isExcerpt) && isCorpus(v.corpus);
}
export function isWorkResult(v: unknown): v is WorkResult {
  return record(v) && ['conversation_id','client_message_id','request_id','prompt_version'].every(k => typeof v[k] === 'string')
    && ['ai','guided'].includes(String(v.mode)) && record(v.message) && typeof v.message.id === 'string' && v.message.role === 'assistant'
    && typeof v.message.content === 'string' && typeof v.message.created_at === 'string' && Number.isFinite(Date.parse(v.message.created_at))
    && (v.case === null || isSalaryCase(v.case)) && (v.work_case === null || isWorkCase(v.work_case)) && !(v.case && v.work_case)
    && (v.scenario === null || isTopic(v.scenario)) && (v.routing === null || isWorkRouting(v.routing))
    && (!v.work_case || v.scenario === v.work_case.scenario) && (!v.case || v.scenario === 'salary_delay')
    && Array.isArray(v.candidates) && v.candidates.every(isCandidate) && Array.isArray(v.sources) && v.sources.every(isExcerpt);
}
export function isWorkAnalysis(v: unknown): v is WorkAnalysis {
  if (!record(v) || !isTopic(v.scenario) || !['needs_facts','ready','needs_review','outside_scope'].includes(String(v.status))
    || typeof v.title !== 'string' || typeof v.summary !== 'string' || !Array.isArray(v.requirements) || !v.requirements.every(isQuestion)
    || !Array.isArray(v.sources) || !v.sources.every(isSource) || !isCorpus(v.corpus) || !texts(v.limitations)
    || typeof v.can_prepare_letter !== 'boolean' || !(v.hours_difference === null || typeof v.hours_difference === 'string' && /^-?\d+(?:\.\d{1,2})?$/.test(v.hours_difference))) return false;
  const ids = new Set(v.sources.map(s => s.id));
  return [v.findings, v.next_steps].every(items => Array.isArray(items) && items.every(item => record(item)
    && ['id','title','text'].every(k => typeof item[k] === 'string') && texts(item.source_ids) && item.source_ids.every(id => ids.has(id))));
}
