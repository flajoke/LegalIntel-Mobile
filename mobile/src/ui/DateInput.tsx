import { TextInput } from 'react-native';
import { readableDate } from '@/domain/salary';
import { useTheme } from './theme';

export type DateInputProps = { label: string; value: string; onChange: (value: string) => void; disabled?: boolean; max?: string };
export function normalizeDate(value: string): string {
  const text = value.trim();
  return /^\d{2}\.\d{2}\.\d{4}$/.test(text) ? text.split('.').reverse().join('-') : text;
}
export function DateInput({ label, value, onChange, disabled }: DateInputProps) {
  const theme = useTheme();
  return <TextInput accessibilityLabel={label} value={readableDate(value)} editable={!disabled} maxLength={10}
    placeholder="ДД.ММ.ГГГГ" placeholderTextColor={theme.muted} keyboardType="numbers-and-punctuation"
    onChangeText={text => onChange(normalizeDate(text))}
    style={{ minHeight: 48, borderWidth: 1, borderColor: theme.border, borderRadius: 12, padding: 12, color: theme.text, backgroundColor: theme.background, fontSize: 16 }} />;
}
