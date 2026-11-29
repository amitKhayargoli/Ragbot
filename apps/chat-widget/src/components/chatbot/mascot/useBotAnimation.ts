import { useEffect, useState } from 'preact/hooks';
import { animations, type BotState } from './animations';
import { useReducedMotion } from './useReducedMotion';

export function useBotAnimation(state: BotState, enabled = true): number {
  const reducedMotion = useReducedMotion();
  const [frame, setFrame] = useState(() => animations[state].frames[0][0]);

  useEffect(() => {
    const animation = animations[state];
    let frameIndex = 0;
    let timer: number | undefined;

    const stop = () => {
      if (timer !== undefined) window.clearTimeout(timer);
      timer = undefined;
    };

    const tick = () => {
      const [nextFrame, duration] = animation.frames[frameIndex];
      setFrame(nextFrame);

      if (frameIndex === animation.frames.length - 1 && !animation.loop) return;

      timer = window.setTimeout(() => {
        frameIndex = (frameIndex + 1) % animation.frames.length;
        tick();
      }, duration);
    };

    stop();
    if (reducedMotion) {
      setFrame(animation.reducedFrame);
    } else if (enabled) {
      tick();
    } else {
      setFrame(animation.frames[0][0]);
    }

    return stop;
  }, [enabled, reducedMotion, state]);

  return frame;
}
