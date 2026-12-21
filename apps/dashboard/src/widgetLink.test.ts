import { describe, expect, it, vi } from 'vitest';
import { buildWidgetEmbedCode, buildWidgetLink } from './widgetLink';

describe('widget deployment links', () => {
  it('uses the configured widget host and preserves the selected theme', () => {
    vi.stubEnv('VITE_WIDGET_BASE_URL', 'https://chat.example/widget/');
    expect(buildWidgetLink('public-key', 'dark')).toBe('https://chat.example/widget/?bot=public-key&theme=dark');
    expect(buildWidgetEmbedCode('public-key', 'dark')).toBe(
      '<script type="module" src="https://chat.example/widget/embed.js" data-ragbot-key="public-key" data-ragbot-theme="dark"></script>',
    );
    vi.unstubAllEnvs();
  });

  it('escapes public keys used in HTML attributes', () => {
    vi.stubEnv('VITE_WIDGET_BASE_URL', 'https://chat.example/widget/');
    expect(buildWidgetEmbedCode('a"&<b')).toContain('data-ragbot-key="a&quot;&amp;&lt;b"');
    vi.unstubAllEnvs();
  });
});
