import assert from 'node:assert/strict';
import test from 'node:test';
import { fetchPublicChatbotConfig, streamPublicChat } from '../src/chatStream.ts';

const encoder = new TextEncoder();

function streamedResponse(chunks: string[]): Response {
  return new Response(new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  }), { status: 200, headers: { 'Content-Type': 'text/event-stream' } });
}

test('streams split token events and sends question history', async () => {
  const requests: Array<{ url: string; body: unknown }> = [];
  const tokens: string[] = [];
  let firstTokens = 0;
  const response = streamedResponse([
    'event: token\ndata: {"text":"Hel',
    'lo "}\n\nevent: token\ndata: {"text":"there"}\n\n',
    'event: done\ndata: {}\n\n',
  ]);

  await streamPublicChat({
    apiBaseUrl: 'https://api.example/',
    deploymentKey: 'public/key',
    question: 'New question',
    history: [{ role: 'user', content: 'Earlier question' }],
    signal: new AbortController().signal,
    onFirstToken: () => { firstTokens += 1; },
    onToken: (token) => { tokens.push(token); },
    fetcher: async (input, init) => {
      requests.push({ url: String(input), body: JSON.parse(String(init?.body)) });
      return response;
    },
  });

  assert.deepEqual(tokens, ['Hello ', 'there']);
  assert.equal(firstTokens, 1);
  assert.equal(requests[0]?.url, 'https://api.example/api/v1/public/deployments/public%2Fkey/chat');
  assert.deepEqual(requests[0]?.body, {
    question: 'New question',
    history: [{ role: 'user', content: 'Earlier question' }],
  });
});

test('surfaces a safe server stream error', async () => {
  const response = streamedResponse([
    'event: error\ndata: {"message":"Please try again shortly."}\n\n',
  ]);
  await assert.rejects(
    streamPublicChat({
      apiBaseUrl: 'https://api.example',
      deploymentKey: 'key',
      question: 'Question',
      history: [],
      signal: new AbortController().signal,
      onFirstToken: () => undefined,
      onToken: () => undefined,
      fetcher: async () => response,
    }),
    /Please try again shortly/,
  );
});

test('rejects a stream that ends without a done event', async () => {
  const response = streamedResponse(['event: token\ndata: {"text":"partial"}\n\n']);
  await assert.rejects(
    streamPublicChat({
      apiBaseUrl: 'https://api.example',
      deploymentKey: 'key',
      question: 'Question',
      history: [],
      signal: new AbortController().signal,
      onFirstToken: () => undefined,
      onToken: () => undefined,
      fetcher: async () => response,
    }),
    /ended unexpectedly/,
  );
});

test('fetches the deployed chatbot name from the public config endpoint', async () => {
  const requests: Array<{ url: string; method: string }> = [];
  const config = await fetchPublicChatbotConfig({
    apiBaseUrl: 'https://api.example/',
    deploymentKey: 'public/key',
    fetcher: async (input, init) => {
      requests.push({ url: String(input), method: init?.method ?? 'GET' });
      return new Response(JSON.stringify({ name: '  MiravoBot  ' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    },
  });

  assert.deepEqual(config, { name: 'MiravoBot' });
  assert.deepEqual(requests, [{
    url: 'https://api.example/api/v1/public/deployments/public%2Fkey/config',
    method: 'GET',
  }]);
});

test('rejects an invalid public chatbot config response', async () => {
  await assert.rejects(
    fetchPublicChatbotConfig({
      apiBaseUrl: 'https://api.example',
      deploymentKey: 'key',
      fetcher: async () => new Response(JSON.stringify({ name: '   ' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    }),
    /configuration is unavailable/,
  );
});
