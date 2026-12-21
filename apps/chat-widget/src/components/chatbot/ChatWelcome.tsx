import type { BotState } from './mascot/animations';
import { BotMascot } from './mascot/BotMascot';
import type { ResolvedWidgetTheme } from './theme';

type ChatWelcomeProps = { state: BotState; theme: ResolvedWidgetTheme; name?: string };

export function ChatWelcome({ state, theme, name = 'Ragbot' }: ChatWelcomeProps) {
  return (
    <div className="rbt-welcome">
      <span className="rbt-welcome__halo">
        <BotMascot className="rbt-welcome__mascot" state={state} size={168} crop="portrait" theme={theme} />
      </span>
      <h1>Hi, I am {name}</h1>
      <p>Ask me anything about this site and I’ll help you find the right answer.</p>
    </div>
  );
}
