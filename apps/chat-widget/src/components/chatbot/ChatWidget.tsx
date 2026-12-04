import { useCallback, useEffect, useId, useRef, useState } from 'preact/hooks';
import { ChatHeader } from './ChatHeader';
import { ChatLauncher } from './ChatLauncher';
import { ChatWelcome } from './ChatWelcome';
import { MessageContent } from './MessageContent';
import type { ChatPhase } from './mascot/mascotState';
import { useMascotController } from './mascot/useMascotController';
import { useResolvedWidgetTheme, type WidgetTheme } from './theme';
import type { ChatHistoryMessage } from '../../chatStream';

export type ChatStreamLifecycle = {
  signal: AbortSignal;
  onFirstToken: () => void;
  onToken: (token: string) => void;
};

export type ChatWidgetProps = {
  onSendMessage?: (
    message: string,
    history: ChatHistoryMessage[],
    lifecycle: ChatStreamLifecycle,
  ) => Promise<void>;
  inactivityMs?: number;
  theme?: WidgetTheme;
};

export function ChatWidget({ onSendMessage, inactivityMs, theme = 'light' }: ChatWidgetProps) {
  const instanceId = useId();
  const panelId = `${instanceId}-panel`;
  const composerId = `${instanceId}-message`;
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState('');
  const [phase, setPhase] = useState<ChatPhase>('idle');
  const [activityKey, setActivityKey] = useState(0);
  const [lastMessage, setLastMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const [messages, setMessages] = useState<Array<ChatHistoryMessage & { id: number }>>([]);
  const committedHistory = useRef<ChatHistoryMessage[]>([]);
  const nextMessageId = useRef(0);
  const requestId = useRef(0);
  const activeRequest = useRef<AbortController | null>(null);
  const panelRef = useRef<HTMLElement>(null);
  const conversationRef = useRef<HTMLDivElement>(null);
  const launcherRef = useRef<HTMLButtonElement>(null);
  const controller = useMascotController({ open, phase, draft, activityKey, inactivityMs });
  const resolvedTheme = useResolvedWidgetTheme(theme);
  const busy = phase === 'thinking' || phase === 'streaming';

  const recordActivity = useCallback(() => {
    controller.wake();
    setActivityKey((value) => value + 1);
  }, [controller.wake]);

  const close = useCallback(() => {
    setOpen(false);
    window.requestAnimationFrame(() => launcherRef.current?.focus());
  }, []);

  const handleKeyDown = (event: KeyboardEvent) => {
    recordActivity();
    if (open && event.key === 'Escape') {
      event.preventDefault();
      close();
    }
  };

  useEffect(() => {
    if (open) window.requestAnimationFrame(() => panelRef.current?.focus());
  }, [open]);

  useEffect(() => () => activeRequest.current?.abort(), []);

  useEffect(() => {
    const conversation = conversationRef.current;
    if (conversation) conversation.scrollTop = conversation.scrollHeight;
  }, [messages, phase]);

  const cancelRequest = useCallback(() => {
    requestId.current += 1;
    activeRequest.current?.abort();
    activeRequest.current = null;
    setPhase('idle');
    recordActivity();
  }, [recordActivity]);

  const send = useCallback(async (message: string, reuseLastUser = false) => {
    const trimmed = message.trim();
    if (!trimmed || !onSendMessage) return;

    activeRequest.current?.abort();
    const id = requestId.current + 1;
    requestId.current = id;
    const abortController = new AbortController();
    activeRequest.current = abortController;
    const userId = nextMessageId.current + 1;
    const assistantId = nextMessageId.current + 2;
    nextMessageId.current = assistantId;
    setLastMessage(trimmed);
    setErrorMessage('');
    setMessages((current) => {
      const next = reuseLastUser
        ? current
        : [...current, { id: userId, role: 'user' as const, content: trimmed }];
      return [...next, { id: assistantId, role: 'assistant' as const, content: '' }];
    });
    setDraft('');
    setPhase('thinking');
    recordActivity();

    try {
      let answer = '';
      const history = committedHistory.current.slice(-12);
      await onSendMessage(trimmed, history, {
        signal: abortController.signal,
        onFirstToken: () => {
          if (requestId.current === id && !abortController.signal.aborted) setPhase('streaming');
        },
        onToken: (token) => {
          if (requestId.current !== id || abortController.signal.aborted) return;
          answer += token;
          setPhase('streaming');
          setMessages((current) => current.map((item) => (
            item.id === assistantId ? { ...item, content: item.content + token } : item
          )));
        },
      });
      if (requestId.current === id && !abortController.signal.aborted) {
        const completedHistory: ChatHistoryMessage[] = [
          ...history,
          { role: 'user', content: trimmed },
          { role: 'assistant', content: answer },
        ];
        committedHistory.current = completedHistory.slice(-12);
        setPhase('complete');
      }
    } catch (error) {
      if (requestId.current !== id) return;
      setMessages((current) => current.filter((item) => item.id !== assistantId));
      if (error instanceof DOMException && error.name === 'AbortError') {
        setPhase('idle');
      } else {
        setErrorMessage(
          error instanceof Error ? error.message : 'I couldn’t complete that request.',
        );
        setPhase('error');
      }
    } finally {
      if (requestId.current === id) activeRequest.current = null;
    }
  }, [onSendMessage, recordActivity]);

  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    void send(draft);
  };

  return (
    <main
      className="rbt-widget"
      data-theme={resolvedTheme}
      data-theme-mode={theme}
      onPointerDown={recordActivity}
      onKeyDown={handleKeyDown}
    >
      {open && (
        <section ref={panelRef} id={panelId} className="rbt-panel" aria-label="Ragbot chat" tabIndex={-1}>
          <ChatHeader state={controller.state} theme={resolvedTheme} onClose={close} />
          <div ref={conversationRef} className="rbt-conversation">
            <ChatWelcome state={controller.state} theme={resolvedTheme} />
            {messages.map((message) => message.content && (
              <div key={message.id} className={`rbt-message rbt-message--${message.role}`}>
                <div className="rbt-message__bubble">
                  {message.role === 'assistant'
                    ? <MessageContent content={message.content} />
                    : message.content}
                </div>
              </div>
            ))}
            {phase === 'error' && (
              <div className="rbt-error" role="alert">
                <span>{errorMessage}</span>
                <button type="button" onClick={() => void send(lastMessage, true)}>Retry</button>
              </div>
            )}
          </div>
          <span className="rbt-status" role="status" aria-live="polite">
            {phase === 'thinking' ? (
              <>
                <span className="rbt-sr-only">{controller.status}</span>
                <span aria-hidden="true">
                  {controller.status.replace(/\.$/, '')}
                  <span className="rbt-loading-dots">...</span>
                </span>
              </>
            ) : controller.status}
          </span>
          {onSendMessage ? (
            <form className="rbt-composer" onSubmit={submit}>
              <label className="rbt-sr-only" for={composerId}>Message Ragbot</label>
              <textarea
                id={composerId}
                rows={1}
                value={draft}
                placeholder="Ask a question…"
                disabled={busy}
                onInput={(event) => {
                  setDraft(event.currentTarget.value);
                  recordActivity();
                }}
              />
              {busy ? (
                <button type="button" className="rbt-send" aria-label="Cancel response" onClick={cancelRequest}>■</button>
              ) : (
                <button type="submit" className="rbt-send" aria-label="Send message" disabled={!draft.trim()}>↑</button>
              )}
            </form>
          ) : (
            <p className="rbt-connection-note">Chat connection will be available when the streaming API is configured.</p>
          )}
        </section>
      )}
      <ChatLauncher
        open={open}
        state={controller.state}
        onToggle={() => setOpen((value) => !value)}
        onGreeting={controller.greet}
        launcherRef={launcherRef}
        controlsId={panelId}
        theme={resolvedTheme}
      />
    </main>
  );
}
