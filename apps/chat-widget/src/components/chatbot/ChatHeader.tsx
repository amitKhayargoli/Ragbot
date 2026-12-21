import type { BotState } from './mascot/animations';
import { BotMascot } from './mascot/BotMascot';
import type { ResolvedWidgetTheme } from './theme';

type ChatHeaderProps = {
  state: BotState;
  theme: ResolvedWidgetTheme;
  name?: string;
  onClose?: () => void;
};

export function ChatHeader({ state, theme, name = 'Ragbot', onClose }: ChatHeaderProps) {
  return (
    <header className="rbt-header">
      <div className="rbt-header__identity">
        <span className="rbt-header__mascot">
          <BotMascot state={state} size={42} crop="square" theme={theme} />
        </span>
        <span>
          <strong>{name}</strong>
          <small><span className="rbt-online-dot" aria-hidden="true" /> Ready to help</small>
        </span>
      </div>
      {onClose && (
        <button className="rbt-icon-button" type="button" aria-label="Close chat" onClick={onClose}>
          <span aria-hidden="true">×</span>
        </button>
      )}
    </header>
  );
}
