import type { BotState } from './animations';

export type ChatPhase = 'idle' | 'thinking' | 'streaming' | 'complete' | 'error';
export type DecorativeReaction = 'greeting' | 'success' | null;

export type MascotStateInput = {
  phase: ChatPhase;
  reaction: DecorativeReaction;
  asleep: boolean;
  hasDraft: boolean;
};

export function resolveMascotState({
  phase,
  reaction,
  asleep,
  hasDraft,
}: MascotStateInput): BotState {
  if (phase === 'error') return 'error';
  if (phase === 'thinking') return 'thinking';
  if (phase === 'streaming') return 'responding';
  if (reaction) return reaction;
  if (asleep) return 'sleeping';
  return hasDraft ? 'listening' : 'idle';
}

export function mascotStatus(phase: ChatPhase): string {
  switch (phase) {
    case 'thinking':
      return 'Ragbot is finding an answer.';
    case 'streaming':
      return 'Ragbot is responding.';
    case 'error':
      return 'Ragbot could not complete the request.';
    case 'complete':
      return 'Ragbot finished responding.';
    default:
      return '';
  }
}
