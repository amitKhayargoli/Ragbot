import { useEffect, useState } from 'preact/hooks';
import {
  animations,
  nextFrameDeadline,
  resolveFrameDuration,
  resolveVisibleFrame,
  type BotState,
} from './animations';
import { useReducedMotion } from './useReducedMotion';

export function useBotAnimation(state: BotState, enabled = true): number {
  const reducedMotion = useReducedMotion();
  const [rendered, setRendered] = useState(() => ({
    state,
    frame: animations[state].frames[0][0],
  }));

  useEffect(() => {
    const animation = animations[state];
    let frameIndex = 0;
    let timer: number | undefined;
    let animationFrame: number | undefined;
    let deadline = performance.now();
    let disposed = false;

    const stop = () => {
      if (timer !== undefined) window.clearTimeout(timer);
      if (animationFrame !== undefined) window.cancelAnimationFrame(animationFrame);
      timer = undefined;
      animationFrame = undefined;
      disposed = true;
    };

    const tick = () => {
      const [nextFrame, durationRange] = animation.frames[frameIndex];
      setRendered({ state, frame: nextFrame });

      if (frameIndex === animation.frames.length - 1 && !animation.loop) return;

      const duration = resolveFrameDuration(durationRange);
      const now = performance.now();
      deadline = nextFrameDeadline(deadline, duration, now);

      timer = window.setTimeout(() => {
        timer = undefined;
        animationFrame = window.requestAnimationFrame(() => {
          animationFrame = undefined;
          if (disposed) return;
          frameIndex = (frameIndex + 1) % animation.frames.length;
          tick();
        });
      }, Math.max(0, deadline - performance.now()));
    };

    if (reducedMotion) {
      setRendered({ state, frame: animation.reducedFrame });
    } else if (enabled) {
      tick();
    } else {
      setRendered({ state, frame: animation.frames[0][0] });
    }

    return stop;
  }, [enabled, reducedMotion, state]);

  return resolveVisibleFrame(state, rendered.state, rendered.frame);
}
