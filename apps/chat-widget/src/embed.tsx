import { render } from 'preact';
import { DeploymentChatWidget } from './DeploymentChatWidget';
import type { WidgetTheme } from './components/chatbot/theme';
import widgetCss from './style.css?inline';
import mascotCss from './components/chatbot/mascot/BotMascot.css?inline';

const script = Array.from(document.scripts).find((item) => item.src === import.meta.url);
const publicKey = script?.dataset.ragbotKey?.trim();

if (!script || !publicKey) {
  console.error('Ragbot embed requires a script with data-ragbot-key.');
} else {
  const requestedTheme = script.dataset.ragbotTheme;
  const theme: WidgetTheme = requestedTheme === 'dark' ? 'dark' : 'light';
  const apiBaseUrl = script.dataset.ragbotApi
    || import.meta.env.VITE_API_BASE_URL
    || new URL(import.meta.url).origin;

  const mount = () => {
    if (!document.body) {
      document.addEventListener('DOMContentLoaded', mount, { once: true });
      return;
    }
    if (document.querySelector('[data-ragbot-embed]')) return;

    const host = document.createElement('div');
    host.dataset.ragbotEmbed = '';
    const shadow = host.attachShadow({ mode: 'open' });
    const styles = document.createElement('style');
    styles.textContent = `:host { color: #241e3c; font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; font-synthesis: none; }\n${widgetCss}\n${mascotCss}`;
    const root = document.createElement('div');
    shadow.append(styles, root);
    document.body.append(host);

    render(
      <DeploymentChatWidget
        theme={theme}
        deploymentKey={publicKey}
        apiBaseUrl={apiBaseUrl}
      />,
      root,
    );
  };
  mount();
}
