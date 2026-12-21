function localServiceUrl(port: number, path = ''): string {
  const url = new URL(window.location.origin);
  url.port = String(port);
  url.pathname = path;
  url.search = '';
  url.hash = '';
  return url.toString();
}

export function buildWidgetLink(publicKey: string, theme: 'light' | 'dark' = 'light'): string {
  const configuredWidgetBaseUrl = (import.meta.env.VITE_WIDGET_BASE_URL ?? '').trim();
  const widgetBaseUrl = configuredWidgetBaseUrl || (import.meta.env.DEV
    ? localServiceUrl(5174, '/widget/')
    : new URL('/widget/', window.location.origin).toString());
  const url = new URL(widgetBaseUrl);
  url.searchParams.set('bot', publicKey);
  if (theme === 'dark') url.searchParams.set('theme', 'dark');
  return url.toString();
}

function escapeAttribute(value: string): string {
  return value.replace(/[&"<>]/g, (character) => ({
    '&': '&amp;', '"': '&quot;', '<': '&lt;', '>': '&gt;',
  })[character]!);
}

export function buildWidgetEmbedCode(publicKey: string, theme: 'light' | 'dark' = 'light'): string {
  const url = new URL(buildWidgetLink(publicKey, theme));
  url.search = '';
  url.pathname = `${url.pathname.replace(/\/$/, '')}/embed.js`;
  return `<script type="module" src="${escapeAttribute(url.toString())}" data-ragbot-key="${escapeAttribute(publicKey)}" data-ragbot-theme="${theme}"></script>`;
}
