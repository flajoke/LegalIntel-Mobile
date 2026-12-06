import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { router, useLocalSearchParams } from 'expo-router';
import { caseFingerprint } from '@/domain/analysis';
import { type WorkAnalysis } from '@/domain/work';
import type { LegalSource, SalaryQuestion } from '@/domain/salary';
import { analyzeWork, refineWork } from '@/services/work';
import { chatStore, useChatState } from '@/state/chatStore';
import { SourceViewer } from '@/features/knowledge/SourceViewer';
import { Button, Dialog, IconButton } from '@/ui/Primitives';
import { CaseFieldInput } from '@/ui/FormFields';
import { normalizeDate } from '@/ui/DateInput';
import { Disclosure } from '@/ui/Disclosure';
import { Text } from '@/ui/Text';
import { useTheme } from '@/ui/theme';

export function WorkAnalysisScreen() {
  const { conversationId } = useLocalSearchParams<{ conversationId?: string }>();
  const { data: stored, storageError } = useChatState();
  const theme = useTheme(), chat = stored.conversations.find(c => c.id === conversationId), value = chat?.workCase;
  const key = value ? caseFingerprint(value) : '';
  const [result, setResult] = useState<{ key: string; value: WorkAnalysis } | null>(null);
  const [error, setError] = useState(''), [attempt, setAttempt] = useState(0);
  const [editing, setEditing] = useState<SalaryQuestion | null>(null), [answer, setAnswer] = useState<string | null>(null);
  const [busy, setBusy] = useState(false), [formError, setFormError] = useState('');
  const [source, setSource] = useState<LegalSource | null>(null);
  const controller = useRef<AbortController | null>(null), sequence = useRef(0);
  const blocked = !chat || !value || !!chat.aiCandidates?.length || !!chat.workRouting || ['pending','failed'].includes(chat.messages.at(-1)?.status ?? '');
  const visible = result?.key === key ? result.value : null;
  useEffect(() => () => { sequence.current++; controller.current?.abort(); }, []);
  useEffect(() => {
    if (blocked || !chat || !value || result?.key === key) return;
    const active = new AbortController(), epoch = ++sequence.current;
    controller.current?.abort(); controller.current = active; setError('');
    analyzeWork(chat.id, value, active.signal).then(value => { if (!active.signal.aborted && epoch === sequence.current) setResult({ key, value }); })
      .catch(e => { if (!active.signal.aborted && epoch === sequence.current) setError(e instanceof Error ? e.message : 'Не удалось получить разбор'); });
    return () => active.abort();
  }, [key, attempt, blocked]);
  const back = () => { if (chat) chatStore.select(chat.id); router.replace('/'); };
  const save = async () => {
    if (!value || !chat || !editing || busy) return;
    const account = chatStore.getAccountId(), active = new AbortController(), epoch = ++sequence.current;
    controller.current?.abort(); controller.current = active; setBusy(true); setFormError('');
    try {
      const updated = await refineWork(chat.id, value, { [editing.field]: editing.kind === 'date' && answer ? normalizeDate(answer) : answer }, active.signal);
      if (active.signal.aborted || epoch !== sequence.current || account !== chatStore.getAccountId()) return;
      setResult({ key: caseFingerprint(updated.case), value: updated.analysis });
      if (!(await chatStore.saveWorkRefinement(chat.id, key, updated.case))) { setResult(null); setAttempt(x => x + 1); throw new Error('Не удалось сохранить уточнение'); }
      setEditing(null);
    } catch (e) { if (!active.signal.aborted) setFormError(e instanceof Error ? e.message : 'Не удалось сохранить'); }
    finally { if (controller.current === active) setBusy(false); }
  };
  const citations = (ids: string[]) => <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>{ids.map(id => {
    const item = visible?.sources.find(s => s.id === id);
    return item ? <Pressable key={id} accessibilityRole="button" onPress={() => setSource(item)} style={{ minHeight: 44, justifyContent: 'center' }}><Text verbatim style={{ color: theme.accent, fontSize: 13 }}>{item.citation}</Text></Pressable> : null;
  })}</View>;
  return <SafeAreaView style={{ flex: 1, backgroundColor: theme.background }}><View style={{ flex: 1, minHeight: 0, width: '100%', maxWidth: 800, alignSelf: 'center' }}>
    <View style={{ padding: 12, flexDirection: 'row', alignItems: 'center', gap: 8 }}><IconButton name="arrow-left" label="Вернуться к чату" onPress={back} />
      <Text accessibilityRole="header" style={{ flex: 1, color: theme.text, fontSize: 21, fontWeight: '600' }}>Анализ ситуации</Text>
      <IconButton name="home" label="На главную" onPress={() => { chatStore.select(null); router.replace('/'); }} /></View>
    <ScrollView contentContainerStyle={{ padding: 18, gap: 14, paddingBottom: 32 }}>
      {blocked ? <><Text style={{ color: theme.text }}>Завершите текущий запрос и сохраните сведения</Text><Button secondary onPress={back}>Вернуться к чату</Button></>
        : visible ? <>
          <View style={{ padding: 18, gap: 12, backgroundColor: theme.accentSoft, borderRadius: 18 }}>
            <Text style={{ color: theme.accent, fontSize: 12, fontWeight: '600' }}>ПРЕДВАРИТЕЛЬНЫЙ РАЗБОР</Text>
            <Text style={{ color: theme.text, fontSize: 21, fontWeight: '600', lineHeight: 28 }}>{visible.title}</Text>
            <Text style={{ color: theme.secondary, lineHeight: 22 }}>{visible.summary}</Text>
            {visible.hours_difference !== null && <Text style={{ color: theme.text, lineHeight: 23 }}>Разница часов по вашим данным: {visible.hours_difference}</Text>}
          </View>
          {visible.requirements.map(q => <View key={q.field} style={{ padding: 16, gap: 10, backgroundColor: theme.surface, borderColor: theme.border, borderWidth: 1, borderRadius: 16 }}>
            <Text style={{ color: theme.text, fontWeight: '600' }}><Text style={{ color: theme.danger }}>* </Text>{q.label}</Text>
            <Text style={{ color: theme.secondary, lineHeight: 22 }}>{q.prompt}</Text>
            <Button secondary onPress={() => { setEditing(q); setAnswer(value?.answers[q.field] ?? null); setFormError(''); }}>Дополнить</Button>
          </View>)}
          <Disclosure title="Что проверить" initialOpen={visible.status === 'needs_review'}>{visible.findings.map(item => <View key={item.id} style={{ gap: 7 }}>
            <Text style={{ color: theme.text, fontSize: 16, fontWeight: '600' }}>{item.title}</Text><Text style={{ color: theme.secondary, lineHeight: 23 }}>{item.text}</Text>{citations(item.source_ids)}
          </View>)}</Disclosure>
          {!!visible.next_steps.length && <Disclosure title="Что делать дальше">{visible.next_steps.map(item => <View key={item.id} style={{ gap: 7 }}><Text style={{ color: theme.text, fontWeight: '600' }}>{item.title}</Text><Text style={{ color: theme.secondary, lineHeight: 23 }}>{item.text}</Text>{citations(item.source_ids)}</View>)}</Disclosure>}
          <Disclosure title="Сведения по ситуации">{value?.summary.map(row => <View key={row.field} style={{ gap: 5 }}><Text style={{ color: theme.secondary, fontSize: 12 }}>{row.label}</Text>
            <Pressable accessibilityRole="button" onPress={() => { const q = value.fields.find(f => f.field === row.field); if (q) { setEditing(q); setAnswer(value.answers[q.field] ?? null); setFormError(''); } }} style={{ minHeight: 44, justifyContent: 'center' }}><Text verbatim style={{ color: theme.text }}>{row.value}</Text></Pressable>
          </View>)}</Disclosure>
          {!!visible.sources.length && <Disclosure title="Нормы по теме">{visible.sources.map(item => <Pressable key={item.id} onPress={() => setSource(item)} style={{ minHeight: 48, paddingVertical: 8, gap: 5 }}><Text verbatim style={{ color: theme.accent }}>{item.citation}</Text><Text verbatim style={{ color: theme.text, lineHeight: 22 }}>{item.title}</Text></Pressable>)}</Disclosure>}
          <Disclosure title="Об оценке">{visible.limitations.map(text => <Text key={text} style={{ color: theme.secondary, lineHeight: 22 }}>{text}</Text>)}</Disclosure>
          {visible.can_prepare_letter && <Button onPress={() => router.push({ pathname: '/documents', params: { conversationId: chat!.id } })}>Подготовить обращение</Button>}
        </> : error ? <><Text style={{ color: theme.danger }}>{error}</Text><Button secondary onPress={() => setAttempt(x => x + 1)}>Повторить</Button></> : <ActivityIndicator color={theme.accent} />}
      {!!storageError && <Text style={{ color: theme.danger }}>{storageError}</Text>}
      <Button secondary onPress={back}>Вернуться к чату</Button>
    </ScrollView>
    {!!editing && <Dialog visible title={editing.label} onClose={() => { if (!busy) setEditing(null); }}><ScrollView style={{ maxHeight: 470 }} contentContainerStyle={{ gap: 12 }} keyboardShouldPersistTaps="handled">
      <Text style={{ color: theme.secondary, lineHeight: 22 }}>{editing.prompt}</Text><CaseFieldInput question={editing} value={answer} onChange={setAnswer} disabled={busy} />
      {!!formError && <Text style={{ color: theme.danger }}>{formError}</Text>}<Button disabled={busy} onPress={() => void save()}>{busy ? 'Сохраняем…' : 'Сохранить'}</Button>
    </ScrollView></Dialog>}
    {source && <SourceViewer source={source} onClose={() => setSource(null)} />}
  </View></SafeAreaView>;
}
