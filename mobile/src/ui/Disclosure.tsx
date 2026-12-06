import { useState, type PropsWithChildren } from 'react';
import { Pressable, View } from 'react-native';
import { Text } from '@/ui/Text';
import { Icon } from './Primitives';
import { useTheme } from './theme';

export function Disclosure({ title, children, initialOpen = false, required = false, subtitle }: PropsWithChildren<{
  title: string; initialOpen?: boolean; required?: boolean; subtitle?: string;
}>) {
  const theme = useTheme();
  const [open, setOpen] = useState(initialOpen);
  return <View style={{ borderWidth: 1, borderColor: theme.border, borderRadius: 17, backgroundColor: theme.surface, overflow: 'hidden' }}>
    <Pressable accessibilityRole="button" accessibilityState={{ expanded: open }} accessibilityLabel={title}
      onPress={() => setOpen(value => !value)} style={{ minHeight: 56, flexDirection: 'row', alignItems: 'center', gap: 12, padding: 16 }}>
      <View style={{ flex: 1, gap: 4 }}><Text style={{ color: theme.text, fontSize: 16, lineHeight: 23, fontWeight: '600' }}>{title}{required && <Text style={{ color: theme.danger }}> *</Text>}</Text>
        {!!subtitle && !open && <Text style={{ color: theme.secondary, fontSize: 12 }}>{subtitle}</Text>}</View>
      <Icon name={open ? 'chevron-up' : 'chevron-down'} size={19} color={theme.secondary} />
    </Pressable>
    {open && <View style={{ padding: 16, paddingTop: 0, gap: 14 }}>{children}</View>}
  </View>;
}
