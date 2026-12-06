import { useLocalSearchParams } from 'expo-router';
import { useChatState } from '@/state/chatStore';
import { SalaryAnalysisScreen } from '@/features/salary/SalaryAnalysisScreen';
import { WorkAnalysisScreen } from '@/features/work/WorkAnalysisScreen';
export default function AnalysisScreen() {
  const { conversationId } = useLocalSearchParams<{ conversationId?: string }>();
  const { data } = useChatState();
  return data.conversations.find(c => c.id === conversationId)?.workCase ? <WorkAnalysisScreen key={conversationId} /> : <SalaryAnalysisScreen key={conversationId} />;
}
