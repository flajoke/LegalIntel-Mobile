import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, ScrollView, TextInput, View } from 'react-native';
import { Text } from '@/ui/Text';
import { SafeAreaView } from 'react-native-safe-area-context';
import { router, useLocalSearchParams } from 'expo-router';
import { randomUUID } from 'expo-crypto';
import { canPrepareLetter, caseFingerprint, defaultAnalysisOptions, type SalaryAnalysis } from '@/domain/analysis';
import { emptyLetterDetails, missingLetterDetails, MAX_DOCUMENTS, MAX_DOCUMENT_TEXT, templateLabel, type DocumentDraft, type LetterDetails, type LetterTemplate } from '@/domain/documents';
import { type Conversation } from '@/domain/chat';
import { localDate, type LegalSource } from '@/domain/salary';
import { SourceViewer } from '@/features/knowledge/SourceViewer';
import { createLetterDraft, exportLetter } from '@/services/documents';
import { analyzeSalary } from '@/services/api';
import { analyzeWork } from '@/services/work';
import type { WorkAnalysis } from '@/domain/work';
import { chatStore, useChatState } from '@/state/chatStore';
import { Button, Dialog, IconButton } from '@/ui/Primitives';
import { DateInput, normalizeDate } from '@/ui/DateInput';
import { Choice, FieldLabel } from '@/ui/FormFields';
import { TemplateLibrary } from './TemplateLibrary';
import { useTheme } from '@/ui/theme';

const back = () => { if (router.canGoBack()) router.back(); else router.replace('/'); };

export function DocumentsScreen() {
  const { conversationId } = useLocalSearchParams<{ conversationId?: string }>();
  const { data, storageError } = useChatState();
  const theme = useTheme();
  const chat = data.conversations.find(c => c.id === conversationId);
  return <SafeAreaView style={{ flex: 1, backgroundColor: theme.background }}>
    <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={{ flex: 1, minHeight: 0 }}>
      <View style={{ flex: 1, minHeight: 0, width: '100%', maxWidth: 800, alignSelf: 'center' }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, padding: 12 }}>
          <IconButton name="arrow-left" label="Вернуться к чату" onPress={() => { if (chat) chatStore.select(chat.id); router.replace('/'); }} />
          <View style={{ flex: 1, gap: 3 }}><Text accessibilityRole="header" style={{ color: theme.text, fontSize: 21, fontWeight: '600' }}>Обращения</Text>
            {chat && <Text verbatim numberOfLines={1} style={{ color: theme.secondary, fontSize: 12 }}>{chat.title}</Text>}</View>
          <IconButton name="home" label="На главную" onPress={() => { chatStore.select(null); router.replace('/'); }} />
        </View>
        {chat ? <DocumentsContent key={chat.id} chat={chat} storageError={storageError} /> : <ScrollView contentContainerStyle={{ padding: 20 }}><TemplateLibrary initialOpen /></ScrollView>}
      </View>
    </KeyboardAvoidingView>
  </SafeAreaView>;
}

function DocumentsContent({ chat, storageError }: { chat: Conversation; storageError: string | null }) {
  const theme = useTheme();
  const drafts = chat.documentDrafts ?? [];
  const value = chat.workCase ?? chat.salaryCase;
  const fingerprint = value ? caseFingerprint(value) : '';
  const caseReady = !!value?.confirmed && value.status === 'complete' && value.answers.jurisdiction === 'russia'
    && value.answers.employment_type === 'employment' && !chat.aiCandidates?.length && !chat.workRouting
    && chat.messages.at(-1)?.status !== 'pending' && chat.messages.at(-1)?.status !== 'failed';
  const options = chat.salaryAnalysis?.caseFingerprint === fingerprint ? chat.salaryAnalysis.options : defaultAnalysisOptions();
  const checkKey = `${fingerprint}:${JSON.stringify(options)}`;
  const [assessment, setAssessment] = useState<{ key: string; value: SalaryAnalysis | WorkAnalysis | null; error: string }>({ key: '', value: null, error: '' });
  const [checkAttempt, setCheckAttempt] = useState(0);
  const checked = assessment.key === checkKey;
  const analysis = checked ? assessment.value : null;
  const canCreate = caseReady && !!analysis && ('scenario' in analysis ? analysis.can_prepare_letter : canPrepareLetter(analysis));
  const [selectedId, setSelectedId] = useState<string | null>(drafts.at(-1)?.id ?? null);
  const [creating, setCreating] = useState(false);
  const [template, setTemplate] = useState<LetterTemplate>('employer');
  const [details, setDetails] = useState<LetterDetails>(drafts.at(-1)?.details ?? emptyLetterDetails());
  const [busy, setBusy] = useState<'draft' | 'pdf' | 'docx' | null>(null);
  const [error, setError] = useState('');
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<keyof LetterDetails, string>>>({});
  const [source, setSource] = useState<LegalSource | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  const scroll = useRef<ScrollView>(null);
  const generation = useRef<string | null>(null);
  useEffect(() => {
    if (!caseReady || !value) return;
    const active = new AbortController();
    (chat.workCase ? analyzeWork(chat.id, chat.workCase, active.signal) : analyzeSalary(chat.id, chat.salaryCase!, options, active.signal)).then(result => {
      if (!active.signal.aborted) setAssessment({ key: checkKey, value: result, error: '' });
    }).catch(e => { if (!active.signal.aborted) setAssessment({ key: checkKey, value: null, error: e instanceof Error ? e.message : 'Не удалось проверить анализ' }); });
    return () => active.abort();
  }, [checkKey, caseReady, checkAttempt]);
  useEffect(() => () => { controller.current?.abort(); }, []);
  useEffect(() => {
    if (generation.current && generation.current !== checkKey) controller.current?.abort();
  }, [checkKey]);
  const current = drafts.find(d => d.id === selectedId) ?? drafts.at(-1);
  const showForm = creating || !current;
  const stale = !current || current.caseFingerprint !== fingerprint;
  const exportReady = canCreate && !!current && !stale && current.text.trim().length >= 80 && !busy;
  const change = (key: keyof LetterDetails, text: string) => {
    setDetails(v => ({ ...v, [key]: text }));
    setFieldErrors(v => ({ ...v, [key]: undefined })); setError('');
  };
  const start = (copy?: DocumentDraft) => {
    setError(''); setFieldErrors({}); setCreating(true);
    if (copy) { setDetails({ ...copy.details }); setTemplate(copy.template); }
  };
  const generate = async () => {
    if (!value || !canCreate || busy || controller.current || drafts.length >= MAX_DOCUMENTS) return;
    const missing = missingLetterDetails(details, template);
    setFieldErrors(missing);
    if (Object.keys(missing).length) {
      setError('Заполните обязательные поля'); scroll.current?.scrollTo({ y: 0, animated: true }); return;
    }
    const day = details.document_date;
    if (day > localDate() && /^\d{4}-\d{2}-\d{2}$/.test(day)) {
      setError('Дата обращения не может быть в будущем'); scroll.current?.scrollTo({ y: 0, animated: true }); return;
    }
    const parsed = new Date(`${day}T00:00:00Z`);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || !Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== day
      || Number(day.slice(0, 4)) < 1900 || Number(day.slice(0, 4)) > 2100 || day > localDate()) {
      setError('Выберите дату обращения в календаре или введите существующую дату как ДД.ММ.ГГГГ.'); scroll.current?.scrollTo({ y: 0, animated: true }); return;
    }
    const active = new AbortController(); controller.current = active; generation.current = checkKey;
    setBusy('draft'); setError('');
    try {
      const id = randomUUID();
      const result = await createLetterDraft(chat.id, id, template, value, details, options, active.signal);
      if (active.signal.aborted) return;
      const draft: DocumentDraft = { id, template, templateVersion: result.template_version, title: result.title, text: result.text,
        details: { ...details }, caseFingerprint: fingerprint, createdAt: result.created_at, updatedAt: result.created_at,
        reviewed: false, warnings: result.warnings, sources: result.sources, ...(chat.workCase ? { scenario: chat.workCase.scenario } : {}) };
      await chatStore.addDocumentDraft(chat.id, draft);
      if (active.signal.aborted) return;
      const retained = chatStore.getSnapshot().data.conversations.find(c => c.id === chat.id)?.documentDrafts?.some(d => d.id === id);
      if (!retained) throw new Error('Кейс изменился или удалён. Проверьте сведения и создайте черновик заново.');
      setSelectedId(id); setCreating(false);
    } catch (e) { if (!active.signal.aborted) setError(e instanceof Error ? e.message : 'Не удалось создать черновик.'); }
    finally { if (controller.current === active) { controller.current = null; generation.current = null; setBusy(null); } }
  };
  const download = async (format: 'pdf' | 'docx') => {
    if (!current || !exportReady || controller.current) return;
    const active = new AbortController(); controller.current = active; generation.current = checkKey;
    setBusy(format); setError('');
    try {
      await exportLetter(current, format, active.signal);
    } catch (e) { if (!active.signal.aborted) setError(e instanceof Error ? e.message : 'Не удалось экспортировать документ.'); }
    finally { if (controller.current === active) { controller.current = null; generation.current = null; setBusy(null); } }
  };
  return <>
    <ScrollView ref={scroll} keyboardShouldPersistTaps="handled" style={{ flex: 1, minHeight: 0 }} indicatorStyle={theme.dark ? 'white' : 'black'} contentContainerStyle={{ padding: 20, paddingTop: 8, paddingBottom: 36, gap: 17 }}>
      <TemplateLibrary initialOpen={!caseReady} scenario={chat.workCase?.scenario ?? 'salary_delay'} />
      {storageError && <Box><Text accessibilityLiveRegion="assertive" style={{ color: theme.danger, lineHeight: 22 }}>{storageError}</Text><Button secondary onPress={() => void chatStore.retrySave()}>Повторить сохранение</Button></Box>}
      {!!error && <Text accessibilityLiveRegion="assertive" style={{ color: theme.danger, lineHeight: 23 }}>{error}</Text>}
      {!!drafts.length && <Box>
        <Heading text={`Сохранённые черновики (${drafts.length}/${MAX_DOCUMENTS})`} />
        {drafts.map(d => <View key={d.id} style={{ flexDirection: 'row', alignItems: 'center', gap: 4, borderWidth: 1, borderColor: current?.id === d.id && !showForm ? theme.accent : theme.border, borderRadius: 12 }}>
          <Pressable disabled={!!busy} accessibilityRole="button" accessibilityState={{ selected: !showForm && current?.id === d.id }}
          onPress={() => { setSelectedId(d.id); setCreating(false); setError(''); }} style={{ flex: 1, padding: 12, minHeight: 54, gap: 5 }}>
          <Text style={{ color: theme.text, fontSize: 14, fontWeight: '600' }}>{templateLabel(d.template)}</Text>
          <Text style={{ color: theme.secondary, fontSize: 12 }}>{new Date(d.updatedAt).toLocaleString('ru-RU')}</Text>
          </Pressable><IconButton name="trash-2" label={`Удалить черновик: ${templateLabel(d.template)}`} disabled={!!busy} onPress={() => setDeleting(d.id)} />
        </View>)}
        <Button secondary disabled={!!busy || !canCreate || drafts.length >= MAX_DOCUMENTS} onPress={() => start()}>Новое обращение</Button>
        {drafts.length >= MAX_DOCUMENTS && <Text style={{ color: theme.secondary, lineHeight: 20 }}>Чтобы создать новый черновик, удалите ненужный из этого чата.</Text>}
      </Box>}
      {!canCreate && <Box><Text style={{ color: theme.text, lineHeight: 23 }}>{!caseReady ? 'Завершите текущий запрос и сохраните сведения о ситуации'
        : !checked ? 'Проверяем анализ…' : assessment.error || (analysis?.status === 'no_delay_detected' ? analysis.summary : 'Сначала дополните сведения и получите разбор ситуации')}</Text>
        {caseReady && <Button secondary onPress={() => router.push({ pathname: '/analysis', params: { conversationId: chat.id } })}>К анализу ситуации</Button>}
        {checked && !!assessment.error && <Button secondary onPress={() => setCheckAttempt(x => x + 1)}>Повторить проверку</Button>}
        {!caseReady && <Button secondary onPress={back}>Вернуться к сведениям</Button>}
      </Box>}
      {showForm && canCreate ? <Box>
        <Heading text="Подготовить обращение" />
        <Select label="Работодателю" selected={template === 'employer'} disabled={!!busy} onPress={() => setTemplate('employer')} />
        <Select label="В трудовую инспекцию" selected={template === 'labor_inspectorate'} disabled={!!busy} onPress={() => setTemplate('labor_inspectorate')} />
        <View style={{ gap: 8 }}><FieldLabel text="Дата обращения" required /><DateInput label="Дата обращения" value={details.document_date} max={localDate()} disabled={!!busy} onChange={v => change('document_date', normalizeDate(v))} /></View>
        <Field label="ФИО заявителя" value={details.applicant_name} error={fieldErrors.applicant_name} disabled={!!busy} onChange={v => change('applicant_name', v)} />
        <Field label="Почтовый адрес заявителя для ответа" value={details.applicant_address} error={fieldErrors.applicant_address} multiline max={600} disabled={!!busy} onChange={v => change('applicant_address', v)} />
        <Field label="Телефон или email (необязательно)" value={details.applicant_contact} disabled={!!busy} onChange={v => change('applicant_contact', v)} />
        <Field label="Наименование работодателя" value={details.employer_name} error={fieldErrors.employer_name} disabled={!!busy} onChange={v => change('employer_name', v)} />
        <Field label="Адрес работодателя" value={details.employer_address} error={fieldErrors.employer_address} multiline max={600} disabled={!!busy} onChange={v => change('employer_address', v)} />
        {template === 'labor_inspectorate' && <Field label="Наименование территориальной инспекции труда" value={details.inspectorate_name} error={fieldErrors.inspectorate_name} disabled={!!busy} onChange={v => change('inspectorate_name', v)} />}
        <Field label="Должность (необязательно)" value={details.job_title} disabled={!!busy} onChange={v => change('job_title', v)} />
        <Field label="Дополнительные обстоятельства (необязательно)" value={details.additional_facts} multiline max={2000} disabled={!!busy} onChange={v => change('additional_facts', v)} />
        <Field label="Перечень приложений (необязательно)" value={details.attachments} multiline max={2000} disabled={!!busy} onChange={v => change('attachments', v)} />
        <Text style={{ color: theme.secondary, fontSize: 12, lineHeight: 19 }}>Впишите только документы, которые приложите при подаче. Файлы здесь не загружаются.</Text>
        {!chat.workCase && <Select checkbox label="Включить просьбу проверить основания для компенсации" selected={details.request_compensation} disabled={!!busy} onPress={() => setDetails(v => ({ ...v, request_compensation: !v.request_compensation }))} />}
        <Button disabled={!!busy || drafts.length >= MAX_DOCUMENTS} onPress={() => void generate()}>Сформировать черновик</Button>
        {!!drafts.length && <Button secondary disabled={!!busy} onPress={() => setCreating(false)}>К сохранённому черновику</Button>}
      </Box> : !showForm && current ? <Box>
        <Heading text={current.title} />
        {stale && <Text style={{ color: theme.danger, lineHeight: 22 }}>Сведения кейса изменились или ещё не подтверждены. Этот черновик относится к предыдущим данным. Для экспорта создайте новый после проверки анкеты.</Text>}
        {current.warnings.map(text => <Text key={text} style={{ color: theme.secondary, fontSize: 12, lineHeight: 20 }}>{text}</Text>)}
        <Field label="Текст обращения" value={current.text} multiline max={MAX_DOCUMENT_TEXT} large disabled={!!busy}
          onChange={text => { void chatStore.editDocumentDraft(chat.id, current.id, { text }); }} />
        <Text style={{ color: theme.secondary, fontSize: 12 }}>Правки сохраняются автоматически · {current.text.length}/{MAX_DOCUMENT_TEXT}</Text>
        {current.text.trim().length < 80 && <Text style={{ color: theme.danger, lineHeight: 21 }}>Для экспорта нужен текст не короче 80 символов.</Text>}
        <Button disabled={!exportReady} onPress={() => void download('pdf')}>{busy === 'pdf' ? 'Готовим PDF…' : 'Скачать PDF'}</Button>
        <Button secondary disabled={!exportReady} onPress={() => void download('docx')}>{busy === 'docx' ? 'Готовим DOCX…' : 'Скачать DOCX'}</Button>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 7 }}>{current.sources.map(s => <Pressable key={s.id} accessibilityRole="button" accessibilityLabel={`Прочитать ${s.citation}`} onPress={() => setSource(s)} style={{ padding: 10, minHeight: 40, borderRadius: 10, backgroundColor: theme.accentSoft }}><Text style={{ color: theme.accent, fontSize: 12 }}>{s.citation}</Text></Pressable>)}</View>
        <Button secondary disabled={!!busy || !canCreate || drafts.length >= MAX_DOCUMENTS} onPress={() => start(current)}>Новый черновик с этими реквизитами</Button>
      </Box> : null}
      {!!busy && <View style={{ gap: 12, alignItems: 'center' }} accessibilityLiveRegion="polite"><ActivityIndicator color={theme.accent} /><Button secondary onPress={() => { controller.current?.abort(); }}>Остановить подготовку</Button></View>}
      <Button secondary onPress={() => { chatStore.select(chat.id); router.replace('/'); }}>Вернуться к чату</Button>
    </ScrollView>
    {!!deleting && <Dialog visible title="Удалить черновик?" onClose={() => setDeleting(null)}>
      <Text style={{ color: theme.secondary, lineHeight: 22, marginBottom: 16 }}>Черновик будет удалён из этого чата. Скачанные файлы останутся.</Text>
      <View style={{ gap: 10 }}><Button danger onPress={() => { const id = deleting; setDeleting(null); void chatStore.removeDocumentDraft(chat.id, id); if (selectedId === id) setSelectedId(null); }}>Удалить</Button>
        <Button secondary onPress={() => setDeleting(null)}>Отмена</Button></View>
    </Dialog>}
    {source && <SourceViewer source={source} onClose={() => setSource(null)} />}
  </>;
}

function Box({ children }: { children: React.ReactNode }) {
  const theme = useTheme();
  return <View style={{ padding: 18, gap: 13, borderRadius: 18, borderWidth: 1, borderColor: theme.border, backgroundColor: theme.surface }}>{children}</View>;
}
function Heading({ text }: { text: string }) {
  const theme = useTheme();
  return <Text accessibilityRole="header" style={{ color: theme.text, fontSize: 18, lineHeight: 26, fontWeight: '600' }}>{text}</Text>;
}
function Field({ label, value, onChange, max = 300, multiline = false, large = false, disabled = false, error }: {
  label: string; value: string; onChange: (value: string) => void; max?: number; multiline?: boolean; large?: boolean; disabled?: boolean; error?: string;
}) {
  const theme = useTheme();
  const required = ['ФИО заявителя', 'Почтовый адрес заявителя для ответа', 'Наименование работодателя', 'Адрес работодателя', 'Наименование территориальной инспекции труда'].includes(label);
  return <View style={{ gap: 7 }}><FieldLabel text={label} required={required} /><TextInput accessibilityLabel={label} value={value} onChangeText={onChange}
    editable={!disabled} multiline={multiline} maxLength={max} textAlignVertical="top" autoCapitalize="sentences"
    style={{ minHeight: large ? 460 : multiline ? 85 : 48, borderWidth: 1, borderColor: error ? theme.danger : theme.border, borderRadius: 12, color: theme.text,
      backgroundColor: theme.background, padding: 12, fontSize: 14, lineHeight: 22, opacity: disabled ? 0.6 : 1 }} />
    {!!error && <Text accessibilityLiveRegion="polite" style={{ color: theme.danger, fontSize: 12, lineHeight: 18 }}>{error}</Text>}</View>;
}
function Select({ label, selected, onPress, checkbox = false, disabled = false }: { label: string; selected: boolean; onPress: () => void; checkbox?: boolean; disabled?: boolean }) {
  return <Choice label={label} selected={selected} onPress={onPress} checkbox={checkbox} disabled={disabled} />;
}
