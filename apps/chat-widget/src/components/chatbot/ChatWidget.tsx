import { useCallback, useEffect, useId, useRef, useState } from 'preact/hooks';
import { ChatHeader } from './ChatHeader';
import { ChatLauncher } from './ChatLauncher';
import { ChatWelcome } from './ChatWelcome';
import type { ChatPhase } from './mascot/mascotState';
import { useMascotController } from './mascot/useMascotController';
import { useResolvedWidgetTheme, type WidgetTheme } from './theme';

export type ChatStreamLifecycle = {
  signal: AbortSignal;
  onFirstToken: () => void;
  onToken: (token: string) => void;
};

export type ChatWidgetProps = {
  onSendMessage?: (message: string, lifecycle: ChatStreamLifecycle) => Promise<void>;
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
  const [response, setResponse] = useState('');
  const requestId = useRef(0);
  const activeRequest = useRef<AbortController | null>(null);
  const panelRef = useRef<HTMLElement>(null);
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

  const cancelRequest = useCallback(() => {
    requestId.current += 1;
    activeRequest.current?.abort();
    activeRequest.current = null;
    setPhase('idle');
    recordActivity();
  }, [recordActivity]);

  const send = useCallback(async (message: string) => {
    const trimmed = message.trim();
    if (!trimmed || !onSendMessage) return;

    activeRequest.current?.abort();
    const id = requestId.current + 1;
    requestId.current = id;
    const abortController = new AbortController();
    activeRequest.current = abortController;
    setLastMessage(trimmed);
    setResponse('');
    setDraft('');
    setPhase('thinking');
    recordActivity();

    try {
      await onSendMessage(trimmed, {
        signal: abortController.signal,
        onFirstToken: () => {
          if (requestId.current === id && !abortController.signal.aborted) setPhase('streaming');
        },
        onToken: (token) => {
          if (requestId.current !== id || abortController.signal.aborted) return;
          setPhase('streaming');
          setResponse((current) => current + token);
        },
      });
      if (requestId.current === id && !abortController.signal.aborted) setPhase('complete');
    } catch (error) {
      if (requestId.current !== id) return;
      setPhase(error instanceof DOMException && error.name === 'AbortError' ? 'idle' : 'error');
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
          <div className="rbt-conversation">
            <ChatWelcome state={controller.state} theme={resolvedTheme} />
            {lastMessage && <div className="rbt-message rbt-message--user"><span>{lastMessage}</span></div>}
            {response && <div className="rbt-message rbt-message--assistant"><span>{response}</span></div>}
            {phase === 'error' && (
              <div className="rbt-error" role="alert">
                <span>I couldn’t complete that request.</span>
                <button type="button" onClick={() => void send(lastMessage)}>Retry</button>
              </div>
            )}
          </div>
          <span className="rbt-status" role="status" aria-live="polite">{controller.status}</span>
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
