import { useEffect, useRef, useState } from 'react';
import { View } from 'react-native';
import { Text } from '@/ui/Text';
import { templateLabel, type LetterTemplate } from '@/domain/documents';
import { exportBlankLetter } from '@/services/documents';
import { Button } from '@/ui/Primitives';
import { Disclosure } from '@/ui/Disclosure';
import { useTheme } from '@/ui/theme';
import { Choice } from '@/ui/FormFields';
import { topicTitles, type TopicId } from '@/domain/work';

export function TemplateLibrary({ initialOpen = false, scenario }: { initialOpen?: boolean; scenario?: TopicId }) {
  const theme = useTheme();
  const [busy, setBusy] = useState(''), [error, setError] = useState('');
  const controller = useRef<AbortController | null>(null);
  const [topic, setTopic] = useState<TopicId>('salary_delay');
  useEffect(() => () => controller.current?.abort(), []);
  const download = async (template: LetterTemplate, format: 'pdf' | 'docx') => {
    if (controller.current) return;
    const active = new AbortController(); controller.current = active;
    setBusy(`${template}:${format}`); setError('');
    try {
      await exportBlankLetter(template, format, active.signal, scenario ?? topic);
    } catch (e) { if (!active.signal.aborted) setError(e instanceof Error ? e.message : 'Не удалось скачать образец.'); }
    finally { if (controller.current === active) { controller.current = null; setBusy(''); } }
  };
  return <Disclosure title="Скачать пустой образец" initialOpen={initialOpen}>
    <Text style={{ color: theme.secondary, lineHeight: 22 }}>Шаблоны обращений для самостоятельного заполнения.</Text>
    {!scenario && <View style={{ gap: 8 }}>{(Object.keys(topicTitles) as TopicId[]).map(item => <Choice key={item} label={topicTitles[item]} selected={topic === item} disabled={!!busy} onPress={() => setTopic(item)} />)}</View>}
    {(['employer', 'labor_inspectorate'] as LetterTemplate[]).map(template => <View key={template} style={{ gap: 9 }}>
      <Text style={{ color: theme.text, fontSize: 15, fontWeight: '600' }}>{templateLabel(template)}</Text>
      <View style={{ flexDirection: 'row', gap: 9 }}><View style={{ flex: 1 }}><Button secondary disabled={!!busy} onPress={() => void download(template, 'docx')}>{busy === `${template}:docx` ? 'Готовим DOCX…' : 'DOCX'}</Button></View>
        <View style={{ flex: 1 }}><Button secondary disabled={!!busy} onPress={() => void download(template, 'pdf')}>{busy === `${template}:pdf` ? 'Готовим PDF…' : 'PDF'}</Button></View></View>
    </View>)}
    {!!error && <Text accessibilityLiveRegion="assertive" style={{ color: theme.danger }}>{error}</Text>}
  </Disclosure>;
}
