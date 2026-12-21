import assert from 'node:assert/strict';
import test from 'node:test';
import { getGreetingReply } from '../src/components/chatbot/greetings.ts';

test('recognizes common greeting-only messages', () => {
  for (const greeting of ['hi', 'Hello!', 'hey there', 'Good morning', 'Hi, Ragbot!', "what's up?"]) {
    assert.equal(getGreetingReply(greeting), 'Hi! How can we help you today?');
  }
});

test('does not intercept a greeting followed by a real request', () => {
  assert.equal(getGreetingReply('Hi, what services do you offer?'), null);
  assert.equal(getGreetingReply('Hello, can you help with pricing?'), null);
  assert.equal(getGreetingReply(''), null);
});
