import { render } from 'preact';
import { ChatWidget } from './components/chatbot/ChatWidget';
import { LifecyclePreview } from './components/chatbot/LifecyclePreview';
import { MascotPreview } from './components/chatbot/MascotPreview';
import type { WidgetTheme } from './components/chatbot/theme';
import { streamPublicChat } from './chatStream';
import './style.css';

const params = new URLSearchParams(window.location.search);
const showPreview = import.meta.env.DEV && params.has('mascot-preview');
const showLifecyclePreview = import.meta.env.DEV && params.has('lifecycle-preview');
const requestedTheme = params.get('theme');
const deploymentKey = params.get('bot')
  ?? params.get('deployment')
  ?? import.meta.env.VITE_DEPLOYMENT_PUBLIC_KEY;
const apiBaseUrl = params.get('api') ?? import.meta.env.VITE_API_BASE_URL ?? window.location.origin;
const widgetTheme: WidgetTheme = import.meta.env.DEV
  && (requestedTheme === 'light' || requestedTheme === 'dark' || requestedTheme === 'auto')
  ? requestedTheme
  : 'light';
if (import.meta.env.DEV && params.has('reduce')) {
  document.documentElement.dataset.reducedMotion = 'true';
}

render(
  showPreview
    ? <MascotPreview />
    : showLifecyclePreview
      ? <LifecyclePreview />
      : (
          <ChatWidget
            theme={widgetTheme}
            onSendMessage={deploymentKey
              ? (question, history, lifecycle) => streamPublicChat({
                  apiBaseUrl: apiBaseUrl || window.location.origin,
                  deploymentKey,
                  question,
                  history,
                  ...lifecycle,
                })
              : undefined}
          />
        ),
  document.getElementById('app')!,
);
