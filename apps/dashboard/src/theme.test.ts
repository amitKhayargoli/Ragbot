import { describe, expect, it } from 'vitest';
import { createRagbotTheme, fontPrimary, fontSecondary } from './theme';

describe('dashboard typography theme', () => {
  it('uses Inter for functional UI and Geist for hierarchy', () => {
    const theme = createRagbotTheme('light');

    expect(theme.typography.fontFamily).toBe(fontSecondary);
    expect(theme.typography.h4.fontFamily).toBe(fontPrimary);
    expect(theme.typography.h6.fontFamily).toBe(fontPrimary);
    expect(theme.typography.button.fontFamily).toBe(fontSecondary);
  });

  it('keeps the requested compact type scale in dark mode', () => {
    const theme = createRagbotTheme('dark');

    expect(theme.typography.h4.fontSize).toBe('28px');
    expect(theme.typography.body1.fontSize).toBe('14px');
    expect(theme.typography.body2.fontSize).toBe('13px');
    expect(theme.typography.button.fontSize).toBe('13px');
  });
});
