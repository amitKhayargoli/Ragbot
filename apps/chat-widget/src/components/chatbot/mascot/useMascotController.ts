import { useCallback, useEffect, useRef, useState } from 'preact/hooks';
import { getAnimationDuration } from './animations';
import { mascotStatus, resolveMascotState, type ChatPhase, type DecorativeReaction } from './mascotState';

const HOVER_COOLDOWN_MS = 5000;
const FIRST_OPEN_KEY = 'ragbot:mascot-first-open-shown';

function hasShownFirstOpen(): boolean {
  try {
    return window.sessionStorage.getItem(FIRST_OPEN_KEY) === 'true';
  } catch {
    return false;
  }
}

function rememberFirstOpen(): void {
  try {
    window.sessionStorage.setItem(FIRST_OPEN_KEY, 'true');
  } catch {
    // The in-memory flag still prevents repeat reactions while this widget is mounted.
  }
}

type MascotControllerOptions = {
  open: boolean;
  phase: ChatPhase;
  focused?: boolean;
  activityKey?: number;
  inactivityMs?: number;
  botName?: string;
};

export function useMascotController({
  open,
  phase,
  focused = false,
  activityKey = 0,
  inactivityMs = 60_000,
  botName = 'Ragbot',
}: MascotControllerOptions) {
  const [reaction, setReaction] = useState<DecorativeReaction>(null);
  const [asleep, setAsleep] = useState(false);
  const reactionTimer = useRef<number | undefined>(undefined);
  const lastGreeting = useRef(0);
  const hasOpened = useRef(hasShownFirstOpen());

  const clearReactionTimer = useCallback(() => {
    if (reactionTimer.current !== undefined) window.clearTimeout(reactionTimer.current);
    reactionTimer.current = undefined;
  }, []);

  const reset = useCallback(() => {
    clearReactionTimer();
    setReaction(null);
    setAsleep(false);
  }, [clearReactionTimer]);

  const playReaction = useCallback((next: Exclude<DecorativeReaction, null>) => {
    clearReactionTimer();
    setReaction(next);
    reactionTimer.current = window.setTimeout(() => {
      setReaction(null);
      reactionTimer.current = undefined;
    }, getAnimationDuration(next));
  }, [clearReactionTimer]);

  const greet = useCallback(() => {
    if (open || phase === 'thinking' || phase === 'streaming' || phase === 'error') return;
    const now = Date.now();
    if (now - lastGreeting.current < HOVER_COOLDOWN_MS) return;
    lastGreeting.current = now;
    playReaction('thinking');
  }, [open, phase, playReaction]);

  useEffect(() => {
    if (open) {
      if (!hasOpened.current) {
        hasOpened.current = true;
        rememberFirstOpen();
        playReaction('success');
      } else {
        clearReactionTimer();
        setReaction(null);
      }
    } else {
      clearReactionTimer();
      setReaction(null);
      setAsleep(false);
    }
  }, [clearReactionTimer, open, playReaction]);

  useEffect(() => {
    if (!focused) return;
    clearReactionTimer();
    setReaction(null);
    setAsleep(false);
  }, [clearReactionTimer, focused]);

  useEffect(() => {
    if (phase === 'thinking' || phase === 'streaming' || phase === 'complete' || phase === 'error') {
      clearReactionTimer();
      setReaction(null);
    }
  }, [clearReactionTimer, phase]);

  useEffect(() => {
    if (!open || phase === 'thinking' || phase === 'streaming') {
      setAsleep(false);
      return;
    }

    setAsleep(false);
    const reactionDelay = reaction ? getAnimationDuration(reaction) : 0;
    const timer = window.setTimeout(() => setAsleep(true), inactivityMs + reactionDelay);
    return () => window.clearTimeout(timer);
  }, [activityKey, inactivityMs, open, phase, reaction]);

  useEffect(() => clearReactionTimer, [clearReactionTimer]);

  const wake = useCallback(() => setAsleep(false), []);
  const state = resolveMascotState({
    phase,
    reaction,
    asleep,
    focused,
  });

  return {
    state,
    status: mascotStatus(phase, botName),
    greet,
    reset,
    wake,
  };
}
