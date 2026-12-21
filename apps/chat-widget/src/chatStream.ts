export type ChatHistoryMessage = {
  role: 'user' | 'assistant';
  content: string;
};

export type PublicChatbotConfig = {
  name: string;
};

export type FetchPublicChatbotConfigInput = {
  apiBaseUrl: string;
  deploymentKey: string;
  signal?: AbortSignal;
  fetcher?: typeof fetch;
};

export type StreamChatCallbacks = {
  onFirstToken: () => void;
  onToken: (token: string) => void;
};

export type StreamPublicChatInput = StreamChatCallbacks & {
  apiBaseUrl: string;
  deploymentKey: string;
  question: string;
  history: ChatHistoryMessage[];
  signal: AbortSignal;
  fetcher?: typeof fetch;
};

type StreamEvent = {
  event: string;
  data: string;
};

function parseEvent(block: string): StreamEvent {
  let event = 'message';
  const data: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith('event:')) event = line.slice('event:'.length).trim();
    if (line.startsWith('data:')) data.push(line.slice('data:'.length).trimStart());
  }
  return { event, data: data.join('\n') };
}

function messageFromResponse(payload: unknown): string {
  if (!payload || typeof payload !== 'object' || !('detail' in payload)) {
    return 'We couldn’t connect to the chatbot. Please try again.';
  }
  const detail = payload.detail;
  return typeof detail === 'string'
    ? detail
    : 'We couldn’t connect to the chatbot. Please try again.';
}

export async function consumeChatStream(
  response: Response,
  callbacks: StreamChatCallbacks,
): Promise<void> {
  if (!response.body) throw new Error('The chatbot returned an empty response. Please try again.');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let firstToken = true;
  let done = false;

  const consume = (block: string) => {
    const message = parseEvent(block);
    if (!message.data) return;
    let payload: unknown;
    try {
      payload = JSON.parse(message.data);
    } catch {
      throw new Error('The chatbot returned an unreadable response. Please try again.');
    }
    if (message.event === 'token') {
      const token = payload && typeof payload === 'object' && 'text' in payload
        ? payload.text
        : null;
      if (typeof token !== 'string') {
        throw new Error('The chatbot returned an unreadable response. Please try again.');
      }
      if (firstToken) {
        firstToken = false;
        callbacks.onFirstToken();
      }
      callbacks.onToken(token);
    } else if (message.event === 'error') {
      const errorMessage = payload && typeof payload === 'object' && 'message' in payload
        ? payload.message
        : null;
      throw new Error(
        typeof errorMessage === 'string'
          ? errorMessage
          : 'We couldn’t complete that request. Please try again.',
      );
    } else if (message.event === 'done') {
      done = true;
    }
  };

  try {
    while (!done) {
      const result = await reader.read();
      buffer += decoder.decode(result.value, { stream: !result.done });
      let boundary = buffer.search(/\r?\n\r?\n/);
      while (boundary >= 0) {
        const block = buffer.slice(0, boundary);
        const separator = buffer.slice(boundary).match(/^\r?\n\r?\n/)?.[0] ?? '\n\n';
        buffer = buffer.slice(boundary + separator.length);
        if (block.trim()) consume(block);
        if (done) break;
        boundary = buffer.search(/\r?\n\r?\n/);
      }
      if (result.done) break;
    }
  } finally {
    await reader.cancel();
  }
  if (!done) throw new Error('The chatbot response ended unexpectedly. Please try again.');
}

export async function fetchPublicChatbotConfig(
  input: FetchPublicChatbotConfigInput,
): Promise<PublicChatbotConfig> {
  const fetcher = input.fetcher ?? fetch;
  const baseUrl = input.apiBaseUrl.replace(/\/$/, '');
  const endpoint = `${baseUrl}/api/v1/public/deployments/${encodeURIComponent(input.deploymentKey)}/config`;
  let response: Response;
  try {
    response = await fetcher(endpoint, {
      method: 'GET',
      headers: { Accept: 'application/json' },
      signal: input.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new Error('We couldn’t load the chatbot configuration.');
  }
  if (!response.ok) {
    throw new Error('The chatbot configuration is unavailable.');
  }
  const payload = await response.json().catch(() => null) as unknown;
  const name = payload && typeof payload === 'object' && 'name' in payload
    ? payload.name
    : null;
  if (typeof name !== 'string' || !name.trim()) {
    throw new Error('The chatbot configuration is unavailable.');
  }
  return { name: name.trim() };
}

export async function streamPublicChat(input: StreamPublicChatInput): Promise<void> {
  const fetcher = input.fetcher ?? fetch;
  const baseUrl = input.apiBaseUrl.replace(/\/$/, '');
  const endpoint = `${baseUrl}/api/v1/public/deployments/${encodeURIComponent(input.deploymentKey)}/chat`;
  let response: Response;
  try {
    response = await fetcher(endpoint, {
      method: 'POST',
      headers: {
        Accept: 'text/event-stream',
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ question: input.question, history: input.history }),
      signal: input.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new Error('We couldn’t connect to the chatbot. Please try again.');
  }
  if (!response.ok) {
    let payload: unknown;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    throw new Error(messageFromResponse(payload));
  }
  await consumeChatStream(response, input);
}
