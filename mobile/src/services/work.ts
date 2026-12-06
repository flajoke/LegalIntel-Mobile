import { ApiError, defaultApiUrl, request } from '@/services/api';
import { isWorkAnalysis, isWorkCase, isWorkResult, workState, type WorkAction, type WorkAnalysis, type WorkCase, type WorkResult } from '@/domain/work';
import type { Conversation, Message } from '@/domain/chat';
import { contextFor } from '@/domain/chat';
import { localDate, record } from '@/domain/salary';

export async function sendWorkTurn(chat: Conversation, message: Message, signal: AbortSignal): Promise<WorkResult> {
  const payload = { conversation_id: chat.id, client_message_id: message.id, message: message.content,
    salary_state: chat.salaryCase ? { version: chat.salaryCase.version, description: chat.salaryCase.description, answers: chat.salaryCase.answers, confirmed: chat.salaryCase.confirmed } : null,
    work_state: chat.workCase ? workState(chat.workCase) : null, candidates: (chat.aiCandidates ?? []).map(({ field, value, evidence }) => ({ field, value, evidence })),
    routing: chat.workRouting ?? null, action: message.workAction ?? { kind: message.aiAction ?? 'message' }, as_of_date: localDate(),
    history: contextFor(chat.messages.slice(0, chat.messages.indexOf(message))).slice(-8).map(m => ({ ...m, content: m.content.slice(-1200) })) };
  const data = await request(defaultApiUrl(), '/api/v1/work/turn', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, signal, 145000);
  if (!isWorkResult(data) || data.conversation_id !== chat.id || data.client_message_id !== message.id) throw new ApiError('Не удалось прочитать ответ помощника');
  return data;
}
export async function analyzeWork(id: string, value: WorkCase, signal: AbortSignal): Promise<WorkAnalysis> {
  const data = await request(defaultApiUrl(), '/api/v1/work/analysis', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ conversation_id: id, state: workState(value) }) }, signal);
  if (!record(data) || data.conversation_id !== id || !isWorkAnalysis(data.analysis) || data.analysis.scenario !== value.scenario) throw new ApiError('Не удалось прочитать разбор ситуации');
  return data.analysis;
}
export async function refineWork(id: string, value: WorkCase, answers: Record<string, string | null>, signal: AbortSignal): Promise<{ case: WorkCase; analysis: WorkAnalysis }> {
  const data = await request(defaultApiUrl(), '/api/v1/work/refine', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ conversation_id: id, state: workState(value), answers }) }, signal);
  if (!record(data) || data.conversation_id !== id || !isWorkCase(data.case) || !isWorkAnalysis(data.analysis)
    || data.case.scenario !== value.scenario || data.analysis.scenario !== value.scenario) throw new ApiError('Не удалось сохранить уточнение');
  return { case: data.case, analysis: data.analysis };
}
