import assert from 'node:assert/strict';
import test from 'node:test';
import {
  animations,
  BOT_FRAME_COUNT,
  durationBounds,
  getAnimationDuration,
  nextFrameDeadline,
  resolveFrameDuration,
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

test('one-shot reaction durations match their frame timelines', () => {
  assert.equal(getAnimationDuration('greeting'), 1180);
  assert.equal(getAnimationDuration('success'), 1380);
});

test('frame deadlines preserve cadence and rebase after a long stall', () => {
  assert.equal(nextFrameDeadline(1000, 100, 1016), 1100);
  assert.equal(nextFrameDeadline(1000, 100, 1201), 1301);
});

test('request and error states take priority over decorative reactions and sleep', () => {
  assert.equal(resolveMascotState({ phase: 'error', reaction: 'success', asleep: true, hasDraft: true }), 'error');
  assert.equal(resolveMascotState({ phase: 'thinking', reaction: 'greeting', asleep: true, hasDraft: true }), 'thinking');
  assert.equal(resolveMascotState({ phase: 'streaming', reaction: 'success', asleep: true, hasDraft: true }), 'responding');
});

test('one-shot fallthrough resolves to the correct ambient state', () => {
  assert.equal(resolveMascotState({ phase: 'complete', reaction: 'success', asleep: false, hasDraft: false }), 'success');
  assert.equal(resolveMascotState({ phase: 'complete', reaction: null, asleep: false, hasDraft: true }), 'listening');
  assert.equal(resolveMascotState({ phase: 'complete', reaction: null, asleep: false, hasDraft: false }), 'idle');
  assert.equal(resolveMascotState({ phase: 'idle', reaction: null, asleep: true, hasDraft: false }), 'sleeping');
});

test('processing and error phases expose independent accessible status text', () => {
  assert.match(mascotStatus('thinking'), /finding an answer/i);
  assert.match(mascotStatus('streaming'), /responding/i);
  assert.match(mascotStatus('error'), /could not complete/i);
  assert.equal(mascotStatus('idle'), '');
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
