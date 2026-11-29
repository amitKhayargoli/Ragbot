import { useEffect, useState } from 'preact/hooks';

export type WidgetTheme = 'light' | 'dark' | 'auto';
export type ResolvedWidgetTheme = Exclude<WidgetTheme, 'auto'>;

const DARK_QUERY = '(prefers-color-scheme: dark)';

export function resolveWidgetTheme(theme: WidgetTheme, prefersDark: boolean): ResolvedWidgetTheme {
  if (theme === 'auto') return prefersDark ? 'dark' : 'light';
  return theme;
}

export function useResolvedWidgetTheme(theme: WidgetTheme): ResolvedWidgetTheme {
  const [prefersDark, setPrefersDark] = useState(false);

  useEffect(() => {
    if (theme !== 'auto') return;
    const media = window.matchMedia(DARK_QUERY);
    const sync = () => setPrefersDark(media.matches);
    sync();
    media.addEventListener('change', sync);
    return () => media.removeEventListener('change', sync);
  }, [theme]);

  return resolveWidgetTheme(theme, prefersDark);
}
