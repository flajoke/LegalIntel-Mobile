import { useState } from 'react';
import { Pressable, ScrollView, View } from 'react-native';
import { Text } from '@/ui/Text';
import { type LegalSource, type SalaryAction, type SalaryCase, type SalaryQuestion } from '@/domain/salary';
import { Button, Dialog, Icon } from '@/ui/Primitives';
import { Disclosure } from '@/ui/Disclosure';
import { CaseFieldInput } from '@/ui/FormFields';
import { useTheme } from '@/ui/theme';
import { SourceViewer } from '@/features/knowledge/SourceViewer';
import { answerLabel } from './QuestionForm';
import type { WorkCase } from '@/domain/work';

export function SalarySummary({ value, disabled, onAction, onAnalyze, onDocuments }: { value: SalaryCase | WorkCase; disabled: boolean; onAction: (action: SalaryAction, label: string) => void; onAnalyze?: () => void; onDocuments?: () => void }) {
  const theme = useTheme();
  const [editing, setEditing] = useState<SalaryQuestion | null>(null);
  const [source, setSource] = useState<LegalSource | null>(null);
  const rows = value.summary.filter(row => row.field !== 'as_of_date');
  const complete = value.status === 'complete';
  if (!rows.length && !complete) return null;
  return <View style={{ maxWidth: 730, width: '100%', alignSelf: 'center', padding: 18, gap: 12 }}>
    <Disclosure title={complete ? 'Сведения сохранены' : 'scenario' in value ? 'Сведения по ситуации' : 'Сведения по выплате'} subtitle={`${rows.length} сведений · нажмите, чтобы посмотреть или изменить`}>
      {rows.map(row => <Pressable key={row.field} disabled={disabled} accessibilityRole="button" accessibilityLabel={`Изменить: ${row.label}`}
        onPress={() => setEditing(value.fields.find(q => q.field === row.field) ?? null)}
        style={{ minHeight: 58, paddingVertical: 10, flexDirection: 'row', alignItems: 'center', gap: 12, opacity: disabled ? 0.5 : 1 }}>
        <View style={{ flex: 1, gap: 5 }}><Text style={{ color: theme.secondary, fontSize: 12 }}>{row.field === 'jurisdiction' ? 'Страна работы' : row.label}</Text>
          <Text verbatim style={{ color: theme.text, fontSize: 14, lineHeight: 21 }}>{row.field === 'jurisdiction' && value.answers.jurisdiction === 'russia' ? 'Россия' : row.value}</Text></View>
        <Icon name="edit-2" size={15} color={theme.muted} />
      </Pressable>)}
      {value.notices.map(text => <Text key={text} style={{ color: theme.secondary, fontSize: 12, lineHeight: 20 }}>{text}</Text>)}
    </Disclosure>
    {value.status === 'review' && <Button disabled={disabled} onPress={() => onAction({ kind: 'confirm' }, 'Подтверждаю введённые сведения')}>Подтвердить сведения</Button>}
    {complete && onAnalyze && <Button disabled={disabled} onPress={onAnalyze}>{'scenario' in value ? 'Посмотреть анализ' : 'Посмотреть анализ выплаты'}</Button>}
    {onDocuments && <Button secondary disabled={disabled} onPress={onDocuments}>Обращения по этому чату</Button>}
    {!!value.sources.length && <Disclosure title="Нормы по теме" subtitle={`${value.sources.length} источников`}>
      {value.sources.map(item => <Pressable key={item.id} accessibilityRole="button" accessibilityLabel={`Прочитать ${item.citation}`} onPress={() => setSource(item)} style={{ paddingVertical: 8, gap: 6 }}>
        <Text verbatim style={{ color: theme.accent, fontSize: 14, fontWeight: '600' }}>{item.citation}</Text>
        <Text verbatim style={{ color: theme.text, fontSize: 14, lineHeight: 21 }}>{item.title}</Text>
      </Pressable>)}
    </Disclosure>}
    {editing && <EditAnswer question={editing} initial={value.answers[editing.field] ?? null} onClose={() => setEditing(null)} onSave={answer => {
      onAction({ kind: 'edit', field: editing.field, value: answer }, `${editing.label}: ${answerLabel(editing, answer)}`); setEditing(null);
    }} />}
    {source && <SourceViewer source={source} onClose={() => setSource(null)} />}
  </View>;
}
function EditAnswer({ question, initial, onClose, onSave }: { question: SalaryQuestion; initial: string | null; onClose: () => void; onSave: (value: string | null) => void }) {
  const theme = useTheme();
  const [value, setValue] = useState(initial);
  return <Dialog visible title={question.field === 'jurisdiction' ? 'Страна работы' : question.label} onClose={onClose}>
    <ScrollView style={{ maxHeight: 460 }} keyboardShouldPersistTaps="handled" contentContainerStyle={{ gap: 14, paddingBottom: 6 }}>
      <Text style={{ color: theme.secondary, lineHeight: 22 }}>{question.prompt}</Text>
      <CaseFieldInput question={question} value={value} onChange={setValue} />
      <Button onPress={() => onSave(value === '' ? null : value)}>Сохранить</Button>
    </ScrollView>
  </Dialog>;
}
