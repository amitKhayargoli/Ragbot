import { render } from 'preact';
import { LifecyclePreview } from './components/chatbot/LifecyclePreview';
import { MascotPreview } from './components/chatbot/MascotPreview';
import type { WidgetTheme } from './components/chatbot/theme';
import { DeploymentChatWidget } from './DeploymentChatWidget';
import './style.css';

const params = new URLSearchParams(window.location.search);
const showPreview = import.meta.env.DEV && params.has('mascot-preview');
const showLifecyclePreview = import.meta.env.DEV && params.has('lifecycle-preview');
const requestedTheme = params.get('theme');
const widgetView = params.get('view') === 'webview' ? 'webview' : 'floating';
const deploymentKey = params.get('bot')
  ?? params.get('deployment')
  ?? import.meta.env.VITE_DEPLOYMENT_PUBLIC_KEY;
const apiBaseUrl = params.get('api') ?? import.meta.env.VITE_API_BASE_URL ?? window.location.origin;
const widgetTheme: WidgetTheme = (requestedTheme === 'light' || requestedTheme === 'dark')
  || (import.meta.env.DEV && requestedTheme === 'auto')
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
          <DeploymentChatWidget
            theme={widgetTheme}
            view={widgetView}
            deploymentKey={deploymentKey}
            apiBaseUrl={apiBaseUrl || window.location.origin}
          />
        ),
  document.getElementById('app')!,
);
