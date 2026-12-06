import { useTheme } from './theme';
export type DateInputProps = { label: string; value: string; onChange: (value: string) => void; disabled?: boolean; max?: string };
export function normalizeDate(value: string): string {
  const text = value.trim();
  return /^\d{2}\.\d{2}\.\d{4}$/.test(text) ? text.split('.').reverse().join('-') : text;
}
export function DateInput({ label, value, onChange, disabled, max }: DateInputProps) {
  const theme = useTheme();
  return <input type="date" aria-label={label} disabled={disabled} value={normalizeDate(value)} max={max} onChange={event => onChange(event.target.value)}
    style={{ boxSizing: 'border-box', width: '100%', minHeight: 48, padding: 12, border: `1px solid ${theme.border}`, borderRadius: 12,
      color: theme.text, backgroundColor: theme.background, colorScheme: theme.dark ? 'dark' : 'light', fontFamily: 'inherit', fontSize: 16 }} />;
}
