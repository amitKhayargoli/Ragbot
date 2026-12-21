import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'preact/hooks';
import { ChatHeader } from './ChatHeader';
import { ChatLauncher } from './ChatLauncher';
import { ChatWelcome } from './ChatWelcome';
import { shouldSendMessage } from './composerKeys';
import { getGreetingReply } from './greetings';
import { MessageContent } from './MessageContent';
import type { ChatPhase } from './mascot/mascotState';
import { useMascotController } from './mascot/useMascotController';
import { useResolvedWidgetTheme, type WidgetTheme } from './theme';
import type { ChatHistoryMessage } from '../../chatStream';
import completionSoundUrl from '../../../../../sounds/good.mp3';

export type ChatStreamLifecycle = {
  signal: AbortSignal;
  onFirstToken: () => void;
  onToken: (token: string) => void;
};

export type ChatWidgetProps = {
  onSendMessage?: (
    message: string,
    history: ChatHistoryMessage[],
    lifecycle: ChatStreamLifecycle
  ) => Promise<void>;
  inactivityMs?: number;
  theme?: WidgetTheme;
  view?: 'floating' | 'webview';
  botName?: string;
};

export function ChatWidget({
  onSendMessage,
  inactivityMs,
  theme = 'light',
  view = 'floating',
  botName = 'Ragbot',
}: ChatWidgetProps) {
  const displayName = botName.trim() || 'Ragbot';
  const webview = view === 'webview';
  const instanceId = useId();
  const panelId = `${instanceId}-panel`;
  const composerId = `${instanceId}-message`;
  const [open, setOpen] = useState(webview);
  const [draft, setDraft] = useState('');
  const [composerFocused, setComposerFocused] = useState(false);
  const [phase, setPhase] = useState<ChatPhase>('idle');
  const [activityKey, setActivityKey] = useState(0);
  const [lastMessage, setLastMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const [messages, setMessages] = useState<
    Array<ChatHistoryMessage & { id: number }>
  >([]);
  const committedHistory = useRef<ChatHistoryMessage[]>([]);
  const nextMessageId = useRef(0);
  const requestId = useRef(0);
  const activeRequest = useRef<AbortController | null>(null);
  const completionAudio = useRef<HTMLAudioElement | null>(null);
  const widgetRef = useRef<HTMLElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const conversationRef = useRef<HTMLDivElement>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const launcherRef = useRef<HTMLButtonElement>(null);
  const controller = useMascotController({
    open,
    phase,
    focused: composerFocused,
    activityKey,
    inactivityMs,
    botName: displayName,
  });
  const resolvedTheme = useResolvedWidgetTheme(theme);
  const busy = phase === 'thinking' || phase === 'streaming';

  useEffect(() => {
    const audio = new Audio(completionSoundUrl);
    audio.preload = 'auto';
    completionAudio.current = audio;
  }, []);

  const playCompletionSound = useCallback(() => {
    const audio = completionAudio.current;
    if (!audio) return;
    audio.currentTime = 0;
    void audio.play().catch(() => undefined);
  }, []);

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
    if (!webview && open && event.key === 'Escape') {
      event.preventDefault();
      close();
    }
  };

  useEffect(() => {
    if (open) window.requestAnimationFrame(() => panelRef.current?.focus());
  }, [open]);

  useEffect(() => {
    if (!webview) return;
    const viewport = window.visualViewport;
    const syncViewport = () => {
      const widget = widgetRef.current;
      if (!widget) return;
      widget.style.setProperty('--rbt-webview-height', `${viewport?.height ?? window.innerHeight}px`);
      widget.style.setProperty('--rbt-webview-top', `${viewport?.offsetTop ?? 0}px`);
    };
    syncViewport();
    viewport?.addEventListener('resize', syncViewport);
    viewport?.addEventListener('scroll', syncViewport);
    window.addEventListener('resize', syncViewport);
    const resizeObserver = new ResizeObserver(syncViewport);
    resizeObserver.observe(document.documentElement);
    return () => {
      resizeObserver.disconnect();
      viewport?.removeEventListener('resize', syncViewport);
      viewport?.removeEventListener('scroll', syncViewport);
      window.removeEventListener('resize', syncViewport);
    };
  }, [webview]);

  useEffect(() => () => activeRequest.current?.abort(), []);

  useEffect(() => {
    const conversation = conversationRef.current;
    if (conversation) conversation.scrollTop = conversation.scrollHeight;
  }, [messages, phase]);

  useLayoutEffect(() => {
    const composer = composerRef.current;
    if (!composer) return;
    composer.style.height = 'auto';
    composer.style.height = `${Math.min(composer.scrollHeight, 92)}px`;
  }, [draft, open]);

  const cancelRequest = useCallback(() => {
    requestId.current += 1;
    activeRequest.current?.abort();
    activeRequest.current = null;
    setPhase('idle');
    controller.reset();
    recordActivity();
  }, [controller.reset, recordActivity]);

  const send = useCallback(
    async (message: string, reuseLastUser = false) => {
      const trimmed = message.trim();
      if (!trimmed || !onSendMessage) return;

      const greetingReply = getGreetingReply(trimmed);
      if (greetingReply) {
        requestId.current += 1;
        activeRequest.current?.abort();
        activeRequest.current = null;
        const userId = nextMessageId.current + 1;
        const assistantId = nextMessageId.current + 2;
        nextMessageId.current = assistantId;
        setLastMessage(trimmed);
        setErrorMessage('');
        setMessages((current) => {
          const next = reuseLastUser
            ? current
            : [
                ...current,
                { id: userId, role: 'user' as const, content: trimmed },
              ];
          return [
            ...next,
            {
              id: assistantId,
              role: 'assistant' as const,
              content: greetingReply,
            },
          ];
        });
        committedHistory.current = [
          ...committedHistory.current.slice(-10),
          { role: 'user', content: trimmed },
          { role: 'assistant', content: greetingReply },
        ];
        setDraft('');
        setPhase('idle');
        recordActivity();
        playCompletionSound();
        return;
      }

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
          : [
              ...current,
              { id: userId, role: 'user' as const, content: trimmed },
            ];
        return [
          ...next,
          { id: assistantId, role: 'assistant' as const, content: '' },
        ];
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
            if (requestId.current === id && !abortController.signal.aborted)
              setPhase('streaming');
          },
          onToken: (token) => {
            if (requestId.current !== id || abortController.signal.aborted)
              return;
            answer += token;
            setPhase('streaming');
            setMessages((current) =>
              current.map((item) =>
                item.id === assistantId
                  ? { ...item, content: item.content + token }
                  : item
              )
            );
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
          playCompletionSound();
        }
      } catch (error) {
        if (requestId.current !== id) return;
        setMessages((current) =>
          current.filter((item) => item.id !== assistantId)
        );
        if (error instanceof DOMException && error.name === 'AbortError') {
          setPhase('idle');
        } else {
          setErrorMessage(
            error instanceof Error
              ? error.message
              : 'We couldn’t complete that request.'
          );
          setPhase('error');
        }
      } finally {
        if (requestId.current === id) activeRequest.current = null;
      }
    },
    [onSendMessage, playCompletionSound, recordActivity]
  );

  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    void send(draft);
  };

  const handleComposerKeyDown = (event: KeyboardEvent) => {
    if (!shouldSendMessage(event)) return;
    event.preventDefault();
    if (draft.trim()) void send(draft);
  };

  return (
    <main
      ref={widgetRef}
      className="rbt-widget"
      data-theme={resolvedTheme}
      data-theme-mode={theme}
      data-view={view}
      onPointerDown={recordActivity}
      onKeyDown={handleKeyDown}
    >
      {open && (
        <section
          ref={panelRef}
          id={panelId}
          className="rbt-panel"
          aria-label={`${displayName} chat`}
          tabIndex={-1}
        >
          <ChatHeader
            state={controller.state}
            theme={resolvedTheme}
            name={displayName}
            onClose={webview ? undefined : close}
          />
          <div ref={conversationRef} className="rbt-conversation">
            <ChatWelcome state={controller.state} theme={resolvedTheme} name={displayName} />
            {messages.map(
              (message) =>
                message.content && (
                  <div
                    key={message.id}
                    className={`rbt-message rbt-message--${message.role}`}
                  >
                    <div className="rbt-message__bubble">
                      {message.role === 'assistant' ? (
                        <MessageContent content={message.content} />
                      ) : (
                        message.content
                      )}
                    </div>
                  </div>
                )
            )}
            {phase === 'error' && (
              <div className="rbt-error" role="alert">
                <span>{errorMessage}</span>
                <button
                  type="button"
                  onClick={() => void send(lastMessage, true)}
                >
                  Retry
                </button>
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
            ) : (
              controller.status
            )}
          </span>
          {onSendMessage ? (
            <form className="rbt-composer" onSubmit={submit}>
              <label className="rbt-sr-only" for={composerId}>
                Message {displayName}
              </label>
              <textarea
                ref={composerRef}
                id={composerId}
                rows={1}
                value={draft}
                placeholder="Ask a question…"
                onFocus={() => setComposerFocused(true)}
                onBlur={() => setComposerFocused(false)}
                onKeyDown={handleComposerKeyDown}
                onInput={(event) => {
                  setDraft(event.currentTarget.value);
                  recordActivity();
                }}
              />
              {busy ? (
                <button
                  type="button"
                  className="rbt-send"
                  aria-label="Cancel response"
                  onClick={cancelRequest}
                >
                  ■
                </button>
              ) : (
                <button
                  type="submit"
                  className="rbt-send"
                  aria-label="Send message"
                  disabled={!draft.trim()}
                >
                  ↑
                </button>
              )}
            </form>
          ) : (
            <p className="rbt-connection-note">
              Chat connection will be available when the streaming API is
              configured.
            </p>
          )}
        </section>
      )}
      {!webview && (
        <ChatLauncher
          open={open}
          state={controller.state}
          onToggle={() => setOpen((value) => !value)}
          onGreeting={controller.greet}
          launcherRef={launcherRef}
          controlsId={panelId}
          theme={resolvedTheme}
        />
      )}
    </main>
  );
}
