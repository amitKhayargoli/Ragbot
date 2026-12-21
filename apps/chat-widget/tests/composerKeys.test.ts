import assert from 'node:assert/strict';
import test from 'node:test';
import { shouldSendMessage } from '../src/components/chatbot/composerKeys.ts';

test('plain Enter sends the message', () => {
  assert.equal(shouldSendMessage({ key: 'Enter', shiftKey: false, isComposing: false }), true);
});

test('Shift+Enter keeps a newline and IME confirmation does not send', () => {
  assert.equal(shouldSendMessage({ key: 'Enter', shiftKey: true, isComposing: false }), false);
  assert.equal(shouldSendMessage({ key: 'Enter', shiftKey: false, isComposing: true }), false);
  assert.equal(shouldSendMessage({ key: 'a', shiftKey: false, isComposing: false }), false);
});
