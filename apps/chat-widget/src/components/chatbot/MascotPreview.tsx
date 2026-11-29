import { useState } from 'preact/hooks';
import { BotMascot } from './mascot/BotMascot';
import type { BotState } from './mascot/animations';

const states: BotState[] = [
  'idle', 'greeting', 'listening', 'thinking', 'responding', 'success', 'sleeping', 'error',
];

export function MascotPreview() {
  const [dark, setDark] = useState(false);
  const theme = dark ? 'dark' : 'light';
  return (
    <main className="rbt-preview" data-theme={theme}>
      <header>
        <div><small>Visual acceptance harness</small><h1>Ragbot mascot states</h1></div>
        <button type="button" onClick={() => setDark((value) => !value)}>{dark ? 'Light theme' : 'Dark theme'}</button>
      </header>
      <section className="rbt-preview__grid">
        {states.map((state) => (
          <article key={state}>
            <BotMascot state={state} size={160} crop="portrait" theme={theme} />
            <strong>{state}</strong>
          </article>
        ))}
      </section>
      <section className="rbt-preview__sizes" aria-label="Mascot sizes">
        <BotMascot state="greeting" size={62} theme={theme} />
        <BotMascot state="responding" size={42} theme={theme} />
        <BotMascot state="success" size={168} crop="portrait" theme={theme} />
      </section>
    </main>
  );
}
