const GREETINGS = new Set([
  'good afternoon',
  'good day',
  'good evening',
  'good morning',
  'greetings',
  'hello',
  'hello there',
  'hey',
  'hey there',
  'hi',
  'hi there',
  'howdy',
  'whats up',
  'yo',
]);

const GREETING_REPLY = 'Hi! How can we help you today?';

function normalizeGreeting(message: string): string {
  return message
    .trim()
    .toLocaleLowerCase()
    .replace(/[’']/g, '')
    .replace(/[^a-z0-9\s]/g, ' ')
    .split(/\s+/)
    .filter((word) => word && word !== 'ragbot')
    .join(' ');
}

export function getGreetingReply(message: string): string | null {
  return GREETINGS.has(normalizeGreeting(message)) ? GREETING_REPLY : null;
}
