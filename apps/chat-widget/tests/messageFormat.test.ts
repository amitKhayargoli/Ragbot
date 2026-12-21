import assert from 'node:assert/strict';
import test from 'node:test';
import { parseAssistantMessage, parseInlineFormatting, parseInlineLinks } from '../src/messageFormat.ts';

test('parses assistant markdown bullets without exposing marker symbols', () => {
  const blocks = parseAssistantMessage(
    'Our services include:\n*   **Native Mobile APP**: Android and iOS\n*   **Hybrid APP**: Flutter and React Native',
  );

  assert.deepEqual(blocks, [
    { type: 'paragraph', content: 'Our services include:' },
    {
      type: 'list',
      ordered: false,
      items: [
        '**Native Mobile APP**: Android and iOS',
        '**Hybrid APP**: Flutter and React Native',
      ],
    },
  ]);
  assert.deepEqual(parseInlineFormatting(blocks[1]?.type === 'list' ? blocks[1].items[0]! : ''), [
    { text: 'Native Mobile APP', bold: true },
    { text: ': Android and iOS', bold: false },
  ]);
});

test('supports numbered lists and leaves ordinary asterisks untouched', () => {
  assert.deepEqual(parseAssistantMessage('1. First step\n2. Second step'), [
    { type: 'list', ordered: true, items: ['First step', 'Second step'] },
  ]);
  assert.deepEqual(parseInlineFormatting('2 * 3 = 6'), [
    { text: '2 * 3 = 6', bold: false },
  ]);
});

test('turns web and email addresses into safe link targets without swallowing punctuation', () => {
  assert.deepEqual(parseInlineLinks('Email info@nitv.co.jp. Facebook: https://www.facebook.com/NewITVenture/'), [
    { text: 'Email ' },
    { text: 'info@nitv.co.jp', href: 'mailto:info@nitv.co.jp' },
    { text: '. Facebook: ' },
    { text: 'https://www.facebook.com/NewITVenture/', href: 'https://www.facebook.com/NewITVenture/' },
  ]);
  assert.deepEqual(parseInlineLinks('[Our Facebook page](https://www.facebook.com/NewITVenture/)'), [
    { text: 'Our Facebook page', href: 'https://www.facebook.com/NewITVenture/' },
  ]);
  assert.deepEqual(parseInlineLinks('[unsafe](javascript:alert(1))'), [
    { text: '[unsafe](javascript:alert(1))' },
  ]);
});
