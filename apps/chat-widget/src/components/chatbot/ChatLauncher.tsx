import type { Ref } from 'preact';
import type { BotState } from './mascot/animations';
import { BotMascot } from './mascot/BotMascot';
import type { ResolvedWidgetTheme } from './theme';

type ChatLauncherProps = {
  open: boolean;
  state: BotState;
  onToggle: () => void;
  onGreeting: () => void;
  launcherRef?: Ref<HTMLButtonElement>;
  controlsId: string;
  theme: ResolvedWidgetTheme;
};

export function ChatLauncher({ open, state, onToggle, onGreeting, launcherRef, controlsId, theme }: ChatLauncherProps) {
  return (
    <button
      className="rbt-launcher"
      ref={launcherRef}
      type="button"
      aria-label={open ? 'Close chat' : 'Open chat'}
      aria-expanded={open}
      aria-controls={controlsId}
      onClick={onToggle}
      onFocus={onGreeting}
      onPointerEnter={onGreeting}
    >
      <BotMascot state={state} size={62} crop="square" active={!open} theme={theme} />
      <span className="rbt-launcher__close" aria-hidden="true" data-visible={open}>
        <span />
        <span />
      </span>
    </button>
  );
}
