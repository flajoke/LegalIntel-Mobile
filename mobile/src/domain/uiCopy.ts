const abbreviation = /^(?:ст|ч|п|г|гг|руб|коп|дн|т|е|д|ул|им|рис|см|др|т\.д|т\.п)$/iu;

export function uiCopy(value: string, protectedTexts: readonly string[] = []): string {
  const fragments = [...new Set(protectedTexts.filter(Boolean))].sort((a, b) => b.length - a.length);
  const fragment = fragments[0];
  if (fragment) return value.split(fragment).map(part => uiCopy(part, fragments.slice(1))).join(fragment);
  return value.replace(/\.(?=\s|$)/g, (dot, offset: number) => {
    const before = value.slice(0, offset);
    const token = before.match(/(?:[\p{L}\d]+\.)*[\p{L}\d]+$/u)?.[0] ?? '';
    if (before.endsWith('.') || abbreviation.test(token) || /^[А-ЯЁA-Z]$/u.test(token)
      || /(?:^|\n)\s*\d+$/.test(before)) return dot;
    return '';
  });
}
