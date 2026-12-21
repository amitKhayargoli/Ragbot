import { useRef, useState } from 'preact/hooks';
import { ChatWidget, type ChatStreamLifecycle } from './ChatWidget';

type PendingRequest = {
  lifecycle: ChatStreamLifecycle;
  resolve: () => void;
  reject: (error: Error) => void;
};

export function LifecyclePreview() {
  const pending = useRef<PendingRequest | null>(null);
  const [requestActive, setRequestActive] = useState(false);

  const sendMessage = (
    _message: string,
    _history: unknown[],
    lifecycle: ChatStreamLifecycle,
  ) => new Promise<void>((resolve, reject) => {
    const finish = () => {
      pending.current = null;
      setRequestActive(false);
    };
    pending.current = {
      lifecycle,
      resolve: () => { finish(); resolve(); },
      reject: (error) => { finish(); reject(error); },
    };
    setRequestActive(true);
    lifecycle.signal.addEventListener('abort', () => {
      finish();
      reject(new DOMException('Request cancelled', 'AbortError'));
    }, { once: true });
  });

  return (
    <div className="rbt-lifecycle-preview">
      <aside aria-label="Lifecycle test controls">
        <strong>Lifecycle controls</strong>
        <button type="button" disabled={!requestActive} onClick={() => pending.current?.lifecycle.onFirstToken()}>
          First token
        </button>
        <button type="button" disabled={!requestActive} onClick={() => pending.current?.lifecycle.onToken('A streamed answer.') }>
          Stream token
        </button>
        <button type="button" disabled={!requestActive} onClick={() => pending.current?.resolve()}>
          Complete
        </button>
        <button type="button" disabled={!requestActive} onClick={() => pending.current?.reject(new Error('Test failure'))}>
          Fail
        </button>
      </aside>
      <ChatWidget onSendMessage={sendMessage} inactivityMs={500} />
    </div>
  );
}
