import { useState } from 'react';
import { ScrollView, View } from 'react-native';
import { Text } from '@/ui/Text';
import { isAnalysisOptions, type AnalysisOptions, type AnalysisRequirement } from '@/domain/analysis';
import type { SalaryCase, SalaryQuestion } from '@/domain/salary';
import { readableDate } from '@/domain/salary';
import { Button, Dialog, IconButton } from '@/ui/Primitives';
import { CaseFieldInput, Choice, FieldLabel, TextField } from '@/ui/FormFields';
import { DateInput, normalizeDate } from '@/ui/DateInput';
import { useTheme } from '@/ui/theme';

export function AnalysisRefinementDialog({ requirement, value, options, onClose, onSave }: {
  requirement: AnalysisRequirement; value: SalaryCase; options: AnalysisOptions; onClose: () => void;
  onSave: (options: AnalysisOptions, answers: Record<string, string | null>) => Promise<void>;
}) {
  const theme = useTheme();
  const [draft, setDraft] = useState<AnalysisOptions>({ ...options, payments: options.payments.map(p => ({ ...p })) });
  const [answers, setAnswers] = useState<Record<string, string | null>>({});
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  const field = requirement.field;
  const current = (key: string): string | null => key in answers ? answers[key] ?? null : value.answers[key] ?? null;
  const put = (key: string, answer: string | null, resetCalendar = true) => {
    setAnswers(old => ({ ...old, [key]: answer }));
    if (answer !== current(key)) {
      if (resetCalendar && (key === 'due_date' || key === 'due_source')) setDraft(old => ({ ...old, deadline_mode: 'unverified' }));
      if (key === 'expected_amount') setDraft(old => ({ ...old, amount_basis: 'unknown' }));
      if (['expected_amount', 'payment_status', 'received_amount', 'last_payment_date'].includes(key)) setDraft(old => ({ ...old, payment_history_complete: false, payments: [] }));
    }
    setError('');
  };
  const set = (patch: Partial<AnalysisOptions>) => { setDraft(old => ({ ...old, ...patch })); setError(''); };
  const input = (key: string) => {
    const q = value.fields.find(q => q.field === key) ?? (key === 'due_source' ? {
      field: 'due_source', label: 'Где указана дата выплаты', prompt: '', hint: '', kind: 'choice', allow_unknown: true,
      options: [{ value: 'contract', label: 'В трудовом договоре' }, { value: 'rules', label: 'В локальных правилах' }, { value: 'notice', label: 'В сообщении работодателя' }, { value: 'assumed', label: 'Это моя оценка' }],
    } as SalaryQuestion : undefined);
    if (!q) return null;
    return <View key={key} style={{ gap: 9 }}>{['choice', 'multi', 'date'].includes(q.kind) && <FieldLabel text={q.label} required />}<CaseFieldInput question={q} value={current(key)} onChange={answer => put(key, answer)} disabled={busy} required /></View>;
  };
  const calendar = requirement.kind === 'deadline' || field === 'due_date' || field === 'due_source';
  const basis = requirement.kind === 'amount_basis' || field === 'expected_amount';
  const paymentKind = field === 'payment_status' ? current('payment_status') : null;
  const changed = requirement.kind === 'confirmation' || JSON.stringify(draft) !== JSON.stringify(options)
    || Object.entries(answers).some(([key, answer]) => answer !== (value.answers[key] ?? null));
  const submit = async () => {
    if (busy || !changed) return;
    setBusy(true); setError('');
    try {
      const clean = { ...draft, payments: draft.payments.map(p => ({ date: normalizeDate(p.date), amount: p.amount.replace(/\s/g, '').replace(',', '.') })) };
      if (!isAnalysisOptions(clean)) throw new Error('Заполните даты и суммы всех поступлений. Дата выбирается в календаре или вводится как ДД.ММ.ГГГГ.');
      const patch = Object.fromEntries(Object.entries(answers).map(([key, answer]) => [key, typeof answer === 'string' && value.fields.find(q => q.field === key)?.kind === 'date' ? normalizeDate(answer) : answer]));
      if ((field === 'due_date' || requirement.kind === 'deadline') && value.answers.payment_type === 'salary' && current('due_source')) patch.due_source = current('due_source');
      await onSave(clean, patch);
      onClose();
    } catch (e) { setError(e instanceof Error ? e.message : 'Не удалось сохранить уточнение.'); }
    finally { setBusy(false); }
  };
  return <Dialog visible title={requirement.title} onClose={() => { if (!busy) onClose(); }}>
    <ScrollView keyboardShouldPersistTaps="handled" style={{ maxHeight: 520 }} contentContainerStyle={{ gap: 16, paddingBottom: 8 }}>
      {!calendar && <Text style={{ color: theme.secondary, lineHeight: 22 }}>{requirement.description}</Text>}
      {field && input(field)}
      {field === 'due_date' && value.answers.payment_type === 'salary' && input('due_source')}
      {calendar && <View style={{ gap: 12 }}>
        {!!current('due_date') && <Text style={{ color: theme.text, lineHeight: 22 }}>Указанная дата выплаты: {readableDate(normalizeDate(current('due_date')!))}.</Text>}
        <Text style={{ color: theme.secondary, lineHeight: 22 }}>{value.answers.payment_type === 'settlement'
          ? 'Сверьте дату окончательного расчёта с работодателем. Для расчёта при увольнении действуют отдельные правила определения даты.'
          : 'Если установленная дата выплаты зарплаты попадает на выходной или праздник, деньги должны выплатить накануне. Выберите, как проверить эту дату.'}</Text>
        <Choice label="Проверить дату по пятидневке: выходные — суббота и воскресенье" selected={draft.deadline_mode === 'federal_five_day'} disabled={busy} onPress={() => set({ deadline_mode: 'federal_five_day' })} />
        <Text style={{ color: theme.secondary, fontSize: 12, lineHeight: 19 }}>Для сменного или другого рабочего календаря укажите точную дату в следующем варианте.</Text>
        <Choice label="Я знаю точную дату, когда деньги должны были поступить" selected={draft.deadline_mode === 'already_adjusted'} disabled={busy} onPress={() => set({ deadline_mode: 'already_adjusted' })} />
        {draft.deadline_mode === 'already_adjusted' && field !== 'due_date' && <View style={{ gap: 8 }}>
          <FieldLabel text="Точная дата выплаты" required /><DateInput label="Точная дата выплаты" value={current('due_date') ?? ''} disabled={busy} onChange={date => put('due_date', date, false)} />
        </View>}
        <Choice label="Пока не знаю точную дату выплаты" selected={draft.deadline_mode === 'unverified'} disabled={busy} onPress={() => set({ deadline_mode: 'unverified' })} />
        {draft.deadline_mode === 'unverified' && <Text style={{ color: theme.secondary, fontSize: 12, lineHeight: 19 }}>Дату можно сверить с работодателем или документами. Пока она неизвестна, рассчитать задержку не получится.</Text>}
      </View>}
      {basis && <View style={{ gap: 9 }}><FieldLabel text="Начисление суммы" required />
        <Choice label="Сумма начислена работодателем к получению после удержаний" selected={draft.amount_basis === 'accrued'} disabled={busy} onPress={() => set({ amount_basis: 'accrued' })} />
        <Choice label="Начисление не подтверждено или есть спор о сумме" selected={draft.amount_basis === 'unknown'} disabled={busy} onPress={() => set({ amount_basis: 'unknown' })} />
      </View>}
      {paymentKind && ['partial', 'full'].includes(paymentKind) && <>
        <TextField label="Всего получено по этой выплате" value={current('received_amount') ?? ''} onChange={v => put('received_amount', v)} money required disabled={busy} />
        <FieldLabel text="Дата последнего поступления" required /><DateInput label="Дата последнего поступления" value={current('last_payment_date') ?? ''} onChange={v => put('last_payment_date', v)} disabled={busy} />
      </>}
      {requirement.kind === 'payments' && <>
        {draft.payments.map((payment, index) => <View key={index} style={{ gap: 9, padding: 12, borderWidth: 1, borderRadius: 12, borderColor: theme.border }}>
          <View style={{ flexDirection: 'row', alignItems: 'center' }}><FieldLabel text={`Поступление ${index + 1}`} /><View style={{ flex: 1 }} />
            <IconButton name="trash-2" label={`Удалить поступление ${index + 1}`} disabled={busy} onPress={() => set({ payments: draft.payments.filter((_, i) => i !== index), payment_history_complete: false })} /></View>
          <FieldLabel text="Дата" required /><DateInput label={`Дата поступления ${index + 1}`} value={payment.date} disabled={busy}
            onChange={date => set({ payments: draft.payments.map((p, i) => i === index ? { ...p, date } : p), payment_history_complete: false })} />
          <TextField label="Сумма, ₽" value={payment.amount} money required disabled={busy}
            onChange={amount => set({ payments: draft.payments.map((p, i) => i === index ? { ...p, amount } : p), payment_history_complete: false })} />
        </View>)}
        <Button secondary disabled={busy || draft.payments.length >= 50} onPress={() => set({ payments: [...draft.payments, { date: '', amount: '' }], payment_history_complete: false })}>Добавить поступление</Button>
        <Choice checkbox label="Указаны все поступления по этой сумме" selected={draft.payment_history_complete} disabled={busy} onPress={() => set({ payment_history_complete: !draft.payment_history_complete })} />
      </>}
      {!!error && <Text accessibilityLiveRegion="assertive" style={{ color: theme.danger, lineHeight: 22 }}>{error}</Text>}
      <Button disabled={busy || !changed} onPress={() => void submit()}>{busy ? 'Пересчитываем…' : 'Сохранить и пересчитать'}</Button>
    </ScrollView>
  </Dialog>;
}
