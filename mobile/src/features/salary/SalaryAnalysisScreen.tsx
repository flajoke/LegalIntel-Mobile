import { useEffect, useRef, useState, type PropsWithChildren } from 'react';
import { ActivityIndicator, Linking, Pressable, ScrollView, View } from 'react-native';
import { Text } from '@/ui/Text';
import { SafeAreaView } from 'react-native-safe-area-context';
import { router, useLocalSearchParams } from 'expo-router';
import { canPrepareLetter, caseFingerprint, defaultAnalysisOptions, type AnalysisOptions, type AnalysisRequirement, type SalaryAnalysis } from '@/domain/analysis';
import type { Conversation } from '@/domain/chat';
import { readableDate, type LegalSource, type SalaryCase } from '@/domain/salary';
import { SourceViewer } from '@/features/knowledge/SourceViewer';
import { analyzeSalary, refineSalary } from '@/services/api';
import { chatStore, useChatState } from '@/state/chatStore';
import { Button, Icon, IconButton } from '@/ui/Primitives';
import { Disclosure } from '@/ui/Disclosure';
import { useTheme } from '@/ui/theme';
import { AnalysisRefinementDialog } from './AnalysisRefinementDialog';

const rubles = (v: string | null) => v === null ? 'Нужны данные' : `${Number(v).toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₽`;
const home = () => { chatStore.select(null); router.replace('/'); };
const analysisKey = (value: SalaryCase, options: AnalysisOptions) => `${caseFingerprint(value)}:${JSON.stringify(options)}`;

export function SalaryAnalysisScreen() {
  const { conversationId } = useLocalSearchParams<{ conversationId?: string }>();
  const { data } = useChatState();
  const theme = useTheme();
  const chat = data.conversations.find(c => c.id === conversationId);
  const value = chat?.salaryCase;
  const back = () => { if (chat) chatStore.select(chat.id); router.replace('/'); };
  const blocked = !value || !!chat?.aiCandidates?.length || chat?.messages.at(-1)?.status === 'pending' || chat?.messages.at(-1)?.status === 'failed';
  return <SafeAreaView style={{ flex: 1, backgroundColor: theme.background }}>
    <View style={{ width: '100%', maxWidth: 800, alignSelf: 'center', flex: 1, minHeight: 0 }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, padding: 12 }}>
        <IconButton name="arrow-left" label="Вернуться к чату" onPress={back} />
        <Text accessibilityRole="header" style={{ flex: 1, color: theme.text, fontSize: 21, fontWeight: '600' }}>Анализ выплаты</Text>
        <IconButton name="home" label="На главную" onPress={home} />
      </View>
      {chat && value && !blocked ? <AnalysisContent key={chat.id} chat={chat} value={value} /> : <View style={{ padding: 24, gap: 16 }}>
        <Text style={{ color: theme.text, lineHeight: 23 }}>{!chat ? 'Выберите чат с выплатой.' : 'Завершите текущий запрос и проверьте предложенные сведения.'}</Text>
        <Button secondary onPress={back}>Вернуться к чату</Button>
      </View>}
    </View>
  </SafeAreaView>;
}

function AnalysisContent({ chat, value }: { chat: Conversation; value: SalaryCase }) {
  const theme = useTheme();
  const { storageError } = useChatState();
  const fingerprint = caseFingerprint(value);
  const saved = chat.salaryAnalysis?.caseFingerprint === fingerprint ? chat.salaryAnalysis.options : defaultAnalysisOptions();
  const target = analysisKey(value, saved);
  const [data, setData] = useState<SalaryAnalysis | null>(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [editing, setEditing] = useState<AnalysisRequirement | null>(null);
  const [source, setSource] = useState<LegalSource | null>(null);
  const loaded = useRef(''), sequence = useRef(0), controller = useRef<AbortController | null>(null);
  useEffect(() => () => { sequence.current++; controller.current?.abort(); }, []);
  useEffect(() => {
    if (loaded.current === target) return;
    const active = new AbortController(), epoch = ++sequence.current;
    controller.current?.abort(); controller.current = active;
    setError(''); setData(null);
    analyzeSalary(chat.id, value, saved, active.signal).then(result => {
      if (active.signal.aborted || sequence.current !== epoch) return;
      loaded.current = target; setData(result);
    }).catch(e => { if (!active.signal.aborted && sequence.current === epoch) setError(e instanceof Error ? e.message : 'Не удалось получить расчёт.'); });
    return () => active.abort();
  }, [target, attempt]);
  const visible = loaded.current === target ? data : null;
  const save = async (options: AnalysisOptions, answers: Record<string, string | null>) => {
    const account = chatStore.getAccountId();
    const active = new AbortController(), epoch = ++sequence.current;
    controller.current?.abort(); controller.current = active;
    const result = await refineSalary(chat.id, value, options, answers, active.signal);
    if (active.signal.aborted || epoch !== sequence.current || account !== chatStore.getAccountId()) throw new Error('Уточнение отменено.');
    loaded.current = analysisKey(result.case, result.options);
    setData(result.analysis); setError('');
    if (!(await chatStore.saveSalaryRefinement(chat.id, fingerprint, result.case, result.options))) {
      loaded.current = ''; setData(null); setAttempt(x => x + 1);
      throw new Error('Не удалось сохранить уточнение. Проверьте сведения и попробуйте снова.');
    }
  };
  const citations = (ids: string[]) => <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>{ids.map(id => {
    const found = visible?.sources.find(s => s.id === id);
    return found ? <Pressable key={id} accessibilityRole="button" accessibilityLabel={`Прочитать ${found.citation}`} onPress={() => setSource(found)}
      style={{ minHeight: 40, padding: 10, justifyContent: 'center', borderRadius: 10, backgroundColor: theme.accentSoft }}>
      <Text verbatim style={{ color: theme.accent, fontSize: 12 }}>{found.citation}</Text>
    </Pressable> : null;
  })}</View>;
  const back = () => { chatStore.select(chat.id); router.replace('/'); };
  return <>
    <ScrollView keyboardShouldPersistTaps="handled" indicatorStyle={theme.dark ? 'white' : 'black'} contentContainerStyle={{ padding: 18, paddingTop: 4, paddingBottom: 32, gap: 14 }}>
      {storageError && <Card><Text style={{ color: theme.danger }}>{storageError}</Text><Button secondary onPress={() => void chatStore.retrySave()}>Повторить сохранение</Button></Card>}
      {visible ? <>
        <Card accent>
          <Text style={{ color: theme.accent, fontSize: 12, fontWeight: '600' }}>ПРЕДВАРИТЕЛЬНАЯ ОЦЕНКА</Text>
          <Text accessibilityRole="header" style={{ color: theme.text, fontSize: 22, lineHeight: 29, fontWeight: '600' }}>{visible.status === 'needs_facts' ? 'Дополните данные для расчёта' : visible.title}</Text>
          <View style={{ gap: 18 }}><View style={{ flexDirection: 'row', gap: 16 }}>
            <Metric label="Дата выплаты" text={visible.deadline.date ? readableDate(visible.deadline.date) : 'Нужно уточнить'} />
            <Metric label="Дни задержки" text={visible.deadline.delay_days === null ? 'Не определены' : String(visible.deadline.delay_days)} />
          </View><View style={{ flexDirection: 'row', gap: 16 }}>
            <Metric label="Остаток выплаты" text={rubles(visible.remaining_amount)} />
            <Metric label="Компенсация" text={rubles(visible.compensation.amount)} />
          </View></View>
          {visible.status === 'no_delay_detected' && <>
            <Text style={{ color: theme.secondary, lineHeight: 22 }}>{visible.summary}</Text>
            <Button secondary onPress={() => setEditing({ id: 'deadline', kind: 'deadline', field: 'due_date', title: 'Дата выплаты', description: 'Проверьте дату, когда деньги должны были поступить', required: true })}>Изменить дату выплаты</Button>
          </>}
        </Card>
        {visible.requirements.map(item => <Card key={item.id}>
          <View style={{ flexDirection: 'row', gap: 6, alignItems: 'flex-start' }}>
            {item.required && <Text style={{ color: theme.danger, lineHeight: 23, fontWeight: '600' }}>*</Text>}
            <Text style={{ flex: 1, minWidth: 0, color: theme.text, fontSize: 16, fontWeight: '600', lineHeight: 23 }}>{item.title}</Text>
          </View>
          <Text style={{ color: theme.secondary, fontSize: 13, lineHeight: 21 }}>{item.description}</Text>
          {item.kind !== 'reference' && <Pressable accessibilityRole="button" accessibilityLabel={`Дополнить: ${item.title}`} onPress={() => setEditing(item)}
            style={{ alignSelf: 'flex-start', minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 7 }}>
            <Icon name="edit-2" size={15} color={theme.accent} /><Text style={{ color: theme.accent, fontSize: 14, fontWeight: '600' }}>Дополнить</Text>
          </Pressable>}
        </Card>)}
        {!visible.requirements.length && !!visible.missing.length && <Card><Text style={{ color: theme.danger, fontWeight: '600' }}>Нужна дополнительная проверка *</Text>
          {visible.missing.map(text => <Text key={text} style={{ color: theme.secondary, lineHeight: 22 }}>{text}</Text>)}
        </Card>}
        <Disclosure title="Как получен результат">
          <Text style={{ color: theme.text, lineHeight: 23 }}>{visible.summary}</Text>
          {visible.findings.map(item => <View key={item.id} style={{ gap: 8, paddingTop: 8 }}>
            <Text style={{ color: theme.text, fontSize: 15, fontWeight: '600' }}>{item.title}</Text>
            <Text style={{ color: theme.secondary, lineHeight: 22 }}>{item.explanation}</Text>
            {item.facts.filter(f => f.label !== 'Дата проверки').map((fact, index) => <Text verbatim key={index} style={{ color: theme.secondary, fontSize: 12 }}>{fact.label}: {fact.value}</Text>)}
            {citations(item.source_ids)}
          </View>)}
        </Disclosure>
        <Disclosure title="Подробности компенсации">
          <Text style={{ color: theme.text, lineHeight: 23 }}>{visible.compensation.explanation}</Text>
          <Text style={{ color: theme.secondary, lineHeight: 22 }}>{visible.compensation.formula}</Text>
          {visible.compensation.segments.map((segment, index) => <View key={index} style={{ gap: 5 }}>
            <Text style={{ color: theme.text }}>{readableDate(segment.start)} — {readableDate(segment.end)}</Text>
            <Text style={{ color: theme.secondary, fontSize: 13 }}>{segment.days} дн. · {rubles(segment.principal)} · ставка {segment.rate_percent}% · {rubles(segment.amount)}</Text>
          </View>)}
          {citations(['tk-236'])}
          <Button secondary onPress={() => { void Linking.openURL(visible.compensation.rate_source_url).catch(() => setError('Не удалось открыть сайт Банка России.')); }}>Ставки Банка России</Button>
        </Disclosure>
        <Disclosure title="Что делать и какие документы собрать">
          {[...visible.next_steps, ...visible.documents].map(item => <View key={item.id} style={{ gap: 8 }}><Text style={{ color: theme.text, fontWeight: '600', lineHeight: 22 }}>{item.title}</Text>
            <Text style={{ color: theme.secondary, lineHeight: 22 }}>{item.text}</Text>{citations(item.source_ids)}</View>)}
        </Disclosure>
        <Disclosure title="Когда обратиться к юристу">
          {(visible.lawyer_reasons.length ? visible.lawyer_reasons : ['При споре о фактах, начислении или сроках, а также перед обращением в суд.']).map(text => <Text key={text} style={{ color: theme.text, lineHeight: 23 }}>{text}</Text>)}
        </Disclosure>
        {!!visible.sources.length && <Disclosure title="Нормы ТК РФ" subtitle={`${visible.sources.length} источников`}>
          {visible.sources.map(item => <Pressable key={item.id} accessibilityRole="button" onPress={() => setSource(item)} style={{ paddingVertical: 8, gap: 5 }}>
            <Text verbatim style={{ color: theme.accent, fontWeight: '600' }}>{item.citation}</Text><Text verbatim style={{ color: theme.text, lineHeight: 22 }}>{item.title}</Text>
          </Pressable>)}
        </Disclosure>}
        <Disclosure title="Об оценке и её ограничениях">
          <Text style={{ color: theme.secondary, lineHeight: 22 }}>{visible.data_quality_explanation}</Text>
          {visible.limitations.map(text => <Text key={text} style={{ color: theme.secondary, lineHeight: 22 }}>{text}</Text>)}
          <Text style={{ color: theme.secondary, lineHeight: 22 }}>{visible.disclaimer}</Text>
        </Disclosure>
        {canPrepareLetter(visible) && <Button onPress={() => router.push({ pathname: '/documents', params: { conversationId: chat.id } })}>Сформировать обращение</Button>}
      </> : error ? <Card><Text accessibilityLiveRegion="assertive" style={{ color: theme.danger }}>{error}</Text><Button secondary onPress={() => { loaded.current = ''; setAttempt(x => x + 1); }}>Повторить расчёт</Button></Card>
        : <View style={{ padding: 28, alignItems: 'center', gap: 12 }}><ActivityIndicator color={theme.accent} /><Text style={{ color: theme.secondary }}>Выполняем расчёт…</Text></View>}
      {!!visible && !!error && <Text style={{ color: theme.danger }}>{error}</Text>}
      <Text style={{ color: theme.secondary, fontSize: 12, lineHeight: 19 }}>Справочная оценка по вашим данным. Не заменяет индивидуальную юридическую консультацию.</Text>
      <Button secondary onPress={back}>Вернуться к чату</Button>
    </ScrollView>
    {editing && visible && <AnalysisRefinementDialog key={editing.id} requirement={editing} value={value} options={visible.options} onSave={save} onClose={() => setEditing(null)} />}
    {source && <SourceViewer source={source} onClose={() => setSource(null)} />}
  </>;
}
function Card({ children, accent = false }: PropsWithChildren<{ accent?: boolean }>) {
  const theme = useTheme();
  return <View style={{ padding: 17, gap: 12, borderRadius: 17, borderWidth: 1, borderColor: theme.border, backgroundColor: accent ? theme.accentSoft : theme.surface }}>{children}</View>;
}
function Metric({ label, text }: { label: string; text: string }) {
  const theme = useTheme();
  return <View style={{ minWidth: 0, flex: 1, gap: 5 }}><Text style={{ color: theme.secondary, fontSize: 12 }}>{label}</Text><Text style={{ color: theme.text, fontSize: 17, fontWeight: '600' }}>{text}</Text></View>;
}
