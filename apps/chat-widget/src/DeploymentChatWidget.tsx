import { useEffect, useState } from 'preact/hooks';
import { fetchPublicChatbotConfig, streamPublicChat } from './chatStream';
import { ChatWidget } from './components/chatbot/ChatWidget';
import type { WidgetTheme } from './components/chatbot/theme';

export const DEFAULT_CHATBOT_NAME = 'Ragbot';

type DeploymentChatWidgetProps = {
  apiBaseUrl: string;
  deploymentKey?: string;
  theme: WidgetTheme;
  view?: 'floating' | 'webview';
};

export function DeploymentChatWidget({
  apiBaseUrl,
  deploymentKey,
  theme,
  view = 'floating',
}: DeploymentChatWidgetProps) {
  const [botName, setBotName] = useState(DEFAULT_CHATBOT_NAME);

  useEffect(() => {
    if (!deploymentKey) {
      setBotName(DEFAULT_CHATBOT_NAME);
      return;
    }
    const controller = new AbortController();
    void fetchPublicChatbotConfig({
      apiBaseUrl,
      deploymentKey,
      signal: controller.signal,
    })
      .then((config) => setBotName(config.name))
      .catch(() => undefined);
    return () => controller.abort();
  }, [apiBaseUrl, deploymentKey]);

  return (
    <ChatWidget
      botName={botName}
      theme={theme}
      view={view}
      onSendMessage={deploymentKey
        ? (question, history, lifecycle) => streamPublicChat({
            apiBaseUrl,
            deploymentKey,
            question,
            history,
            ...lifecycle,
          })
        : undefined}
    />
  );
}
