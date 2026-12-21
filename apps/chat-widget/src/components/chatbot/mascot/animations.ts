export type BotState =
  | 'idle'
  | 'greeting'
  | 'listening'
  | 'thinking'
  | 'completion'
  | 'responding'
  | 'success'
  | 'sleeping'
  | 'error';

export type BotDuration = number | readonly [minimum: number, maximum: number];

export type BotFrame = readonly [index: number, duration: BotDuration];

export type MascotSpriteId = 'default' | 'thinking' | 'completion';

export type BotAnimation = {
  frames: readonly BotFrame[];
  loop: boolean;
  reducedFrame: number;
};

export const BOT_FRAME_COUNT = 6;

export function getMascotSprite(state: BotState): MascotSpriteId {
  if (state === 'thinking') return 'thinking';
  if (state === 'completion') return 'completion';
  return 'default';
}

export function durationBounds(duration: BotDuration): readonly [minimum: number, maximum: number] {
  return typeof duration === 'number' ? [duration, duration] : duration;
}

export function resolveFrameDuration(duration: BotDuration, random = Math.random): number {
  const [minimum, maximum] = durationBounds(duration);
  return Math.round(minimum + (maximum - minimum) * random());
}

export function nextFrameDeadline(deadline: number, duration: number, now: number): number {
  return (now - deadline > duration ? now : deadline) + duration;
}

export function getAnimationDuration(state: BotState): number {
  return animations[state].frames.reduce((total, [, duration]) => total + durationBounds(duration)[1], 0);
}

export function resolveVisibleFrame(
  state: BotState,
  renderedState: BotState,
  renderedFrame: number,
): number {
  return state === renderedState ? renderedFrame : animations[state].frames[0][0];
}

export const animations: Record<BotState, BotAnimation> = {
  idle: {
    frames: [[0, 1000]],
    loop: false,
    reducedFrame: 0,
  },
  greeting: {
    frames: [[0, 100], [1, 180], [2, 460], [3, 220], [5, 220]],
    loop: false,
    reducedFrame: 1,
  },
  listening: {
    frames: [[0, [1600, 2800]], [4, 90], [5, 110], [0, 120]],
    loop: true,
    reducedFrame: 0,
  },
  thinking: {
    frames: [[0, 420], [1, 240], [2, 240], [3, 600], [4, 240], [5, 240]],
    loop: true,
    reducedFrame: 0,
  },
  completion: {
    frames: [[0, 100], [1, 100], [2, 100], [3, 120], [4, 120], [5, 160]],
    loop: false,
    reducedFrame: 5,
  },
  responding: {
    frames: [[0, 720], [1, 260], [5, 720], [4, 110]],
    loop: true,
    reducedFrame: 1,
  },
  success: {
    frames: [[1, 140], [2, 440], [3, 380], [2, 240], [5, 180]],
    loop: false,
    reducedFrame: 2,
  },
  sleeping: {
    frames: [[3, 1000]],
    loop: false,
    reducedFrame: 3,
  },
  error: {
    frames: [[5, 1000]],
    loop: false,
    reducedFrame: 5,
  },
};
