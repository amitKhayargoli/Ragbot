import type { BotState } from './mascot/animations';
import { BotMascot } from './mascot/BotMascot';
import type { ResolvedWidgetTheme } from './theme';

type ChatWelcomeProps = { state: BotState; theme: ResolvedWidgetTheme };

export function ChatWelcome({ state, theme }: ChatWelcomeProps) {
  return (
    <div className="rbt-welcome">
      <span className="rbt-welcome__halo">
        <BotMascot className="rbt-welcome__mascot" state={state} size={168} crop="portrait" theme={theme} />
      </span>
      <h1>Hi, I’m Ragbot</h1>
      <p>Ask me anything about this site and I’ll help you find the right answer.</p>
    </div>
  );
}
