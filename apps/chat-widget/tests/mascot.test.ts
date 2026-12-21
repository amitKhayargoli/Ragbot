import assert from 'node:assert/strict';
import test from 'node:test';
import {
  animations,
  BOT_FRAME_COUNT,
  durationBounds,
  getAnimationDuration,
  getMascotSprite,
  nextFrameDeadline,
  resolveFrameDuration,
  resolveVisibleFrame,
} from '../src/components/chatbot/mascot/animations.ts';
import { mascotStatus, resolveMascotState } from '../src/components/chatbot/mascot/mascotState.ts';
import { resolveAssetStatus } from '../src/components/chatbot/mascot/mascotAssets.ts';
import { resolveWidgetTheme } from '../src/components/chatbot/theme.ts';

test('all animation frames stay within the six-frame sprite', () => {
  for (const [state, animation] of Object.entries(animations)) {
    assert.ok(animation.frames.length > 0, `${state} has frames`);
    for (const [frame, duration] of animation.frames) {
      const [minimum, maximum] = durationBounds(duration);
      assert.ok(frame >= 0 && frame < BOT_FRAME_COUNT, `${state} frame ${frame} is valid`);
      assert.ok(minimum >= 80, `${state} avoids flashing`);
      assert.ok(maximum >= minimum, `${state} duration range is ordered`);
    }
    assert.ok(animation.reducedFrame >= 0 && animation.reducedFrame < BOT_FRAME_COUNT);
  }
});

test('variable holds stay within their configured timing range', () => {
  const duration = [2400, 5200] as const;
  assert.equal(resolveFrameDuration(duration, () => 0), 2400);
  assert.equal(resolveFrameDuration(duration, () => 0.5), 3800);
  assert.equal(resolveFrameDuration(duration, () => 1), 5200);
});

test('idle stays on the neutral frame instead of replaying delight frames', () => {
  assert.deepEqual(animations.idle.frames, [[0, 1000]]);
  assert.equal(animations.idle.loop, false);
});

test('one-shot reaction durations match their frame timelines', () => {
  assert.equal(getAnimationDuration('greeting'), 1180);
  assert.equal(getAnimationDuration('success'), 1380);
  assert.equal(getAnimationDuration('completion'), 700);
});

test('thinking uses its dedicated six-frame sheet with restrained timing', () => {
  assert.equal(getMascotSprite('thinking'), 'thinking');
  assert.equal(getMascotSprite('idle'), 'default');
  assert.equal(getMascotSprite('error'), 'default');
  assert.deepEqual(
    animations.thinking.frames,
    [[0, 420], [1, 240], [2, 240], [3, 600], [4, 240], [5, 240]],
  );
  assert.equal(getAnimationDuration('thinking'), 1980);
  assert.equal(animations.thinking.reducedFrame, 0);
});

test('completion uses a one-shot transition ending on the idle frame', () => {
  assert.equal(getMascotSprite('completion'), 'completion');
  assert.deepEqual(
    animations.completion.frames,
    [[0, 100], [1, 100], [2, 100], [3, 120], [4, 120], [5, 160]],
  );
  assert.equal(animations.completion.loop, false);
  assert.equal(animations.completion.reducedFrame, 5);
});

test('frame deadlines preserve cadence and rebase after a long stall', () => {
  assert.equal(nextFrameDeadline(1000, 100, 1016), 1100);
  assert.equal(nextFrameDeadline(1000, 100, 1201), 1301);
});

test('a sprite-sheet handoff never reuses the previous state frame index', () => {
  assert.equal(resolveVisibleFrame('idle', 'completion', 5), 0);
  assert.equal(resolveVisibleFrame('completion', 'completion', 5), 5);
  assert.equal(resolveVisibleFrame('thinking', 'success', 4), 0);
});

test('request and error states take priority over focus, reactions, and sleep', () => {
  assert.equal(resolveMascotState({ phase: 'error', reaction: 'thinking', asleep: true, focused: true }), 'error');
  assert.equal(resolveMascotState({ phase: 'thinking', reaction: null, asleep: true, focused: true }), 'thinking');
  assert.equal(resolveMascotState({ phase: 'streaming', reaction: null, asleep: true, focused: true }), 'thinking');
});

test('hover uses thinking and completed replies leave the mascot idle', () => {
  assert.equal(resolveMascotState({ phase: 'idle', reaction: 'thinking', asleep: false, focused: false }), 'thinking');
  assert.equal(resolveMascotState({ phase: 'complete', reaction: null, asleep: false, focused: false }), 'idle');
  assert.equal(resolveMascotState({ phase: 'idle', reaction: null, asleep: false, focused: false }), 'idle');
  assert.equal(resolveMascotState({ phase: 'idle', reaction: null, asleep: true, focused: false }), 'sleeping');
});

test('composer focus keeps the mascot idle instead of entering listening', () => {
  assert.equal(resolveMascotState({ phase: 'idle', reaction: 'success', asleep: true, focused: true }), 'idle');
  assert.equal(resolveMascotState({ phase: 'complete', reaction: 'success', asleep: false, focused: true }), 'idle');
});

test('processing and error phases expose independent accessible status text', () => {
  assert.match(mascotStatus('thinking'), /finding an answer/i);
  assert.match(mascotStatus('streaming'), /responding/i);
  assert.match(mascotStatus('error'), /could not complete/i);
  assert.equal(mascotStatus('idle'), '');
  assert.equal(mascotStatus('thinking', 'MiravoBot'), 'MiravoBot is finding an answer.');
  assert.equal(mascotStatus('complete', 'MiravoBot'), 'MiravoBot finished responding.');
});

test('asset loading falls back without hiding the functional launcher', () => {
  assert.equal(resolveAssetStatus(true, true), 'sprite');
  assert.equal(resolveAssetStatus(false, true), 'fallback');
  assert.equal(resolveAssetStatus(false, false), 'failed');
});

test('light is explicit while auto follows the host color preference', () => {
  assert.equal(resolveWidgetTheme('light', true), 'light');
  assert.equal(resolveWidgetTheme('dark', false), 'dark');
  assert.equal(resolveWidgetTheme('auto', false), 'light');
  assert.equal(resolveWidgetTheme('auto', true), 'dark');
});
