import { Children, type ComponentProps } from 'react';
import { Text as NativeText } from 'react-native';
import { uiCopy } from '@/domain/uiCopy';

export function Text({ children, verbatim = false, ...props }: ComponentProps<typeof NativeText> & { verbatim?: boolean }) {
  return <NativeText {...props}>{verbatim ? children : Children.map(children, child => typeof child === 'string' ? uiCopy(child) : child)}</NativeText>;
}
