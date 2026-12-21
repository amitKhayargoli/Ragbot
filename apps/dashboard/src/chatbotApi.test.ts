import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './apiClient';
import {
  createChatbot,
  createDeployment,
  defaultChatbotConfiguration,
  listChatbots,
  updateChatbot,
  updateDeployment,
} from './chatbotApi';

const chatbotWire = {
  id: 'bot-1',
  name: 'WorldTVGo helper',
  description: 'Answers plan questions',
  status: 'active',
  knowledge_base_id: 'kb-1',
  configuration: {
    system_prompt: 'Answer using only the supplied knowledge.',
    welcome_message: 'How can I help?',
    fallback_message: 'I could not find that.',
    temperature: 0.2,
    max_output_tokens: 512,
  },
  created_at: '2026-11-30T00:00:00Z',
  updated_at: '2026-11-30T00:00:00Z',
};

const deploymentWire = {
  id: 'dep-1',
  chatbot_id: 'bot-1',
  knowledge_base_id: 'kb-1',
  name: 'WorldTVGo widget',
  public_key: 'pk_live_1234567890',
  status: 'active',
  allowed_origins: ['https://worldtvgo.com'],
  created_at: '2026-11-30T00:00:00Z',
  updated_at: '2026-11-30T00:00:00Z',
};

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

describe('chatbot API', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it('maps chatbots and their configuration to camelCase', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse([chatbotWire])));

    const [chatbot] = await listChatbots();

    expect(chatbot).toMatchObject({
      id: 'bot-1',
      knowledgeBaseId: 'kb-1',
      configuration: { welcomeMessage: 'How can I help?', maxOutputTokens: 512 },
    });
  });

  it('creates a chatbot against the given knowledge base with snake_case payload', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(chatbotWire, 201));
    vi.stubGlobal('fetch', fetchMock);

    await createChatbot({
      name: 'WorldTVGo helper',
      knowledgeBaseId: 'kb-1',
      description: 'Answers plan questions',
      configuration: defaultChatbotConfiguration,
    });

    const [path, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(path).toBe('/api/v1/chatbots');
    expect(init.method).toBe('POST');
    expect(JSON.parse(String(init.body))).toMatchObject({
      name: 'WorldTVGo helper',
      knowledge_base_id: 'kb-1',
      configuration: {
        system_prompt: defaultChatbotConfiguration.systemPrompt,
        welcome_message: defaultChatbotConfiguration.welcomeMessage,
        fallback_message: defaultChatbotConfiguration.fallbackMessage,
        temperature: 0.2,
        max_output_tokens: 512,
      },
    });
  });

  it('patches an existing chatbot', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ...chatbotWire, name: 'Renamed' }));
    vi.stubGlobal('fetch', fetchMock);

    const updated = await updateChatbot('bot-1', {
      name: 'Renamed',
      knowledgeBaseId: 'kb-1',
      description: '',
      configuration: defaultChatbotConfiguration,
    });

    expect(updated.name).toBe('Renamed');
    expect((fetchMock.mock.calls[0] as [string, RequestInit])[0]).toBe('/api/v1/chatbots/bot-1');
    expect((fetchMock.mock.calls[0] as [string, RequestInit])[1].method).toBe('PATCH');
  });

  it('sends a dark widget theme when configuring a chatbot', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      ...chatbotWire,
      configuration: { ...chatbotWire.configuration, theme: 'dark' },
    }));
    vi.stubGlobal('fetch', fetchMock);
    const updated = await updateChatbot('bot-1', {
      name: chatbotWire.name,
      knowledgeBaseId: 'kb-1',
      description: chatbotWire.description,
      configuration: { ...defaultChatbotConfiguration, theme: 'dark' },
    });
    expect(updated.configuration.theme).toBe('dark');
    expect(JSON.parse(String((fetchMock.mock.calls[0] as [string, RequestInit])[1].body))
      .configuration.theme).toBe('dark');
  });

  it('surfaces a duplicate name conflict as a coded ApiError', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({
      detail: { code: 'duplicate_chatbot_name', message: 'A chatbot with this name already exists.' },
    }, 409)));

    const error = await listChatbots().catch((reason: unknown) => reason);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 409, code: 'duplicate_chatbot_name' });
  });

  it('creates a deployment with its allowed origins', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(deploymentWire, 201));
    vi.stubGlobal('fetch', fetchMock);

    const deployment = await createDeployment({
      chatbotId: 'bot-1',
      name: 'WorldTVGo widget',
      allowedOrigins: ['https://worldtvgo.com'],
    });

    expect(deployment).toMatchObject({
      publicKey: 'pk_live_1234567890',
      allowedOrigins: ['https://worldtvgo.com'],
    });
    expect(JSON.parse(String((fetchMock.mock.calls[0] as [string, RequestInit])[1].body))).toMatchObject({
      chatbot_id: 'bot-1',
      allowed_origins: ['https://worldtvgo.com'],
    });
  });

  it('updates allowed origins on an existing deployment', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      ...deploymentWire,
      allowed_origins: ['https://worldtvgo.com', 'https://chat.example.com'],
    }));
    vi.stubGlobal('fetch', fetchMock);

    const deployment = await updateDeployment('dep-1', {
      name: 'WorldTVGo widget',
      allowedOrigins: ['https://worldtvgo.com', 'https://chat.example.com'],
    });

    expect(deployment.allowedOrigins).toContain('https://chat.example.com');
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/deployments/dep-1', expect.objectContaining({
      method: 'PATCH',
      body: JSON.stringify({
        name: 'WorldTVGo widget',
        allowed_origins: ['https://worldtvgo.com', 'https://chat.example.com'],
      }),
    }));
  });
});
