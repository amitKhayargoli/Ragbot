import type { BotState } from './animations';

export type ChatPhase = 'idle' | 'thinking' | 'streaming' | 'complete' | 'error';
export type DecorativeReaction = 'thinking' | 'success' | null;

export type MascotStateInput = {
  phase: ChatPhase;
  reaction: DecorativeReaction;
  asleep: boolean;
  focused: boolean;
};

export function resolveMascotState({
  phase,
  reaction,
  asleep,
  focused,
}: MascotStateInput): BotState {
  if (phase === 'error') return 'error';
  if (phase === 'thinking' || phase === 'streaming') return 'thinking';
  if (focused) return 'idle';
  if (reaction) return reaction;
  if (asleep) return 'sleeping';
  return 'idle';
}

export function mascotStatus(phase: ChatPhase, botName = 'Ragbot'): string {
  const name = botName.trim() || 'Ragbot';
  switch (phase) {
    case 'thinking':
      return `${name} is finding an answer.`;
    case 'streaming':
      return `${name} is responding.`;
    case 'error':
      return `${name} could not complete the request.`;
    case 'complete':
      return `${name} finished responding.`;
    default:
      return '';
  }
}
