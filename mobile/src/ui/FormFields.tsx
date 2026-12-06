import { Pressable, TextInput, View } from 'react-native';
import { Text } from '@/ui/Text';
import type { SalaryQuestion } from '@/domain/salary';
import { DateInput } from './DateInput';
import { useTheme } from './theme';

export function FieldLabel({ text, required = false }: { text: string; required?: boolean }) {
  const theme = useTheme();
  return <Text style={{ color: theme.text, fontSize: 14, lineHeight: 21, fontWeight: '500' }}>{text}{required && <Text style={{ color: theme.danger }}> *</Text>}</Text>;
}
export function Choice({ label, selected, onPress, disabled = false, checkbox = false }: { label: string; selected: boolean; onPress: () => void; disabled?: boolean; checkbox?: boolean }) {
  const theme = useTheme();
  return <Pressable accessibilityRole={checkbox ? 'checkbox' : 'radio'} accessibilityState={{ checked: selected, disabled }} disabled={disabled} onPress={onPress}
    style={{ minHeight: 48, padding: 12, gap: 12, flexDirection: 'row', alignItems: 'center', borderRadius: 12,
      borderWidth: 1, borderColor: selected ? theme.accent : theme.border, backgroundColor: selected ? theme.accentSoft : theme.background, opacity: disabled ? 0.5 : 1 }}>
    <View style={{ height: 20, width: 20, borderRadius: checkbox ? 4 : 10, borderWidth: 2, borderColor: selected ? theme.accent : theme.muted, alignItems: 'center', justifyContent: 'center' }}>
      {selected && <View style={{ width: 10, height: 10, borderRadius: checkbox ? 1 : 5, backgroundColor: theme.accent }} />}
    </View>
    <Text style={{ color: theme.text, fontSize: 14, lineHeight: 21, flex: 1 }}>{label}</Text>
  </Pressable>;
}
export function TextField({ label, value, onChange, money = false, required = false, disabled = false }: { label: string; value: string; onChange: (text: string) => void; money?: boolean; required?: boolean; disabled?: boolean }) {
  const theme = useTheme();
  return <View style={{ gap: 8 }}><FieldLabel text={label} required={required} /><TextInput accessibilityLabel={label} value={value} onChangeText={onChange} editable={!disabled}
    keyboardType={money ? 'decimal-pad' : 'default'} maxLength={money ? 16 : 240} placeholderTextColor={theme.muted}
    style={{ minHeight: 48, borderWidth: 1, borderColor: theme.border, borderRadius: 12, padding: 12, color: theme.text, backgroundColor: theme.background, fontSize: 16 }} /></View>;
}
export function CaseFieldInput({ question, value, onChange, disabled, required = false }: { question: SalaryQuestion; value: string | null; onChange: (value: string | null) => void; disabled?: boolean; required?: boolean }) {
  const multi = question.kind === 'multi';
  if (question.kind === 'choice' || multi) return <View style={{ gap: 8 }}>
    {question.options.map(option => <Choice key={option.value} label={option.label} selected={value?.split(',').includes(option.value) ?? false} disabled={disabled}
      checkbox={multi} onPress={() => {
        if (!multi) { onChange(option.value); return; }
        const selected = value?.split(',') ?? [];
        onChange(option.value === 'none' ? 'none' : selected.includes(option.value) ? selected.filter(x => x !== option.value).join(',')
          : [...selected.filter(x => x !== 'none'), option.value].join(','));
      }} />)}
    {question.allow_unknown && <Choice label="Не знаю" selected={value === null} disabled={disabled} onPress={() => onChange(null)} />}
  </View>;
  return <View style={{ gap: 8 }}>{question.kind === 'date' ? <DateInput label={question.label} value={value ?? ''} onChange={onChange} disabled={disabled} />
    : <TextField label={question.label} value={value ?? ''} onChange={onChange} money={question.kind === 'money'} disabled={disabled} required={required} />}
    {question.allow_unknown && <Choice label="Не знаю" selected={value === null} disabled={disabled} onPress={() => onChange(null)} />}
  </View>;
}
