import { useCallback, useEffect, useRef, useState } from 'preact/hooks';
import { getAnimationDuration } from './animations';
import { mascotStatus, resolveMascotState, type ChatPhase, type DecorativeReaction } from './mascotState';

const HOVER_COOLDOWN_MS = 5000;

type MascotControllerOptions = {
  open: boolean;
  phase: ChatPhase;
  draft: string;
  activityKey?: number;
  inactivityMs?: number;
};

export function useMascotController({
  open,
  phase,
  draft,
  activityKey = 0,
  inactivityMs = 60_000,
}: MascotControllerOptions) {
  const [reaction, setReaction] = useState<DecorativeReaction>(null);
  const [asleep, setAsleep] = useState(false);
  const reactionTimer = useRef<number | undefined>(undefined);
  const lastGreeting = useRef(0);

  const clearReactionTimer = useCallback(() => {
    if (reactionTimer.current !== undefined) window.clearTimeout(reactionTimer.current);
    reactionTimer.current = undefined;
  }, []);

  const playReaction = useCallback((next: Exclude<DecorativeReaction, null>) => {
    clearReactionTimer();
    setReaction(next);
    reactionTimer.current = window.setTimeout(() => {
      setReaction(null);
      reactionTimer.current = undefined;
    }, getAnimationDuration(next));
  }, [clearReactionTimer]);

  const greet = useCallback(() => {
    if (phase === 'thinking' || phase === 'streaming' || phase === 'error') return;
    const now = Date.now();
    if (now - lastGreeting.current < HOVER_COOLDOWN_MS) return;
    lastGreeting.current = now;
    playReaction('greeting');
  }, [phase, playReaction]);

  useEffect(() => {
    if (!open) {
      setAsleep(false);
      return;
    }
    lastGreeting.current = Date.now();
    playReaction('greeting');
  }, [open, playReaction]);

  useEffect(() => {
    if (phase === 'complete') playReaction('success');
  }, [phase, playReaction]);

  useEffect(() => {
    if (!open || phase === 'thinking' || phase === 'streaming') {
      setAsleep(false);
      return;
    }

    setAsleep(false);
    const timer = window.setTimeout(() => setAsleep(true), inactivityMs);
    return () => window.clearTimeout(timer);
  }, [activityKey, inactivityMs, open, phase]);

  useEffect(() => clearReactionTimer, [clearReactionTimer]);

  const wake = useCallback(() => setAsleep(false), []);
  const state = resolveMascotState({
    phase,
    reaction,
    asleep,
    hasDraft: draft.trim().length > 0,
  });

  return {
    state,
    status: mascotStatus(phase),
    greet,
    wake,
  };
}
