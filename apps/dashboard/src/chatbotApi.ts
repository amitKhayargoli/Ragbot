import { request } from './apiClient';
import type { Chatbot, ChatbotConfiguration, Deployment } from './types';

interface ChatbotConfigurationWire {
  theme?: 'light' | 'dark';
  system_prompt: string;
  welcome_message: string;
  fallback_message: string;
  temperature: number;
  max_output_tokens: number;
}

interface ChatbotWire {
  id: string;
  name: string;
  description: string;
  status: string;
  knowledge_base_id: string | null;
  configuration: ChatbotConfigurationWire;
  created_at: string;
  updated_at: string;
}

interface DeploymentWire {
  id: string;
  chatbot_id: string;
  knowledge_base_id: string;
  name: string;
  public_key: string;
  status: string;
  allowed_origins: string[];
  created_at: string;
  updated_at: string;
}

export const defaultChatbotConfiguration: ChatbotConfiguration = {
  theme: 'light',
  systemPrompt: 'Answer using only the supplied knowledge. Cite sources and say when the answer is unknown.',
  welcomeMessage: 'How can I help?',
  fallbackMessage: 'I could not find that in the available information.',
  temperature: 0.2,
  maxOutputTokens: 512,
};

function configurationToWire(configuration: ChatbotConfiguration): ChatbotConfigurationWire {
  return {
    theme: configuration.theme,
    system_prompt: configuration.systemPrompt,
    welcome_message: configuration.welcomeMessage,
    fallback_message: configuration.fallbackMessage,
    temperature: configuration.temperature,
    max_output_tokens: configuration.maxOutputTokens,
  };
}

function mapChatbot(value: ChatbotWire): Chatbot {
  return {
    id: value.id,
    name: value.name,
    description: value.description,
    status: value.status,
    knowledgeBaseId: value.knowledge_base_id,
    configuration: {
      theme: value.configuration.theme ?? 'light',
      systemPrompt: value.configuration.system_prompt,
      welcomeMessage: value.configuration.welcome_message,
      fallbackMessage: value.configuration.fallback_message,
      temperature: value.configuration.temperature,
      maxOutputTokens: value.configuration.max_output_tokens,
    },
    createdAt: value.created_at,
    updatedAt: value.updated_at,
  };
}

function mapDeployment(value: DeploymentWire): Deployment {
  return {
    id: value.id,
    chatbotId: value.chatbot_id,
    knowledgeBaseId: value.knowledge_base_id,
    name: value.name,
    publicKey: value.public_key,
    status: value.status,
    allowedOrigins: value.allowed_origins,
    createdAt: value.created_at,
    updatedAt: value.updated_at,
  };
}

export interface ChatbotInput {
  name: string;
  knowledgeBaseId: string;
  description: string;
  configuration: ChatbotConfiguration;
}

export async function listChatbots(signal?: AbortSignal): Promise<Chatbot[]> {
  const values = await request<ChatbotWire[]>('/api/v1/chatbots', { signal });
  return values.map(mapChatbot);
}

export async function createChatbot(input: ChatbotInput): Promise<Chatbot> {
  const value = await request<ChatbotWire>('/api/v1/chatbots', {
    method: 'POST',
    body: JSON.stringify({
      name: input.name,
      knowledge_base_id: input.knowledgeBaseId,
      description: input.description,
      configuration: configurationToWire(input.configuration),
    }),
  });
  return mapChatbot(value);
}

export async function updateChatbot(
  chatbotId: string,
  input: ChatbotInput,
): Promise<Chatbot> {
  const value = await request<ChatbotWire>(`/api/v1/chatbots/${chatbotId}`, {
    method: 'PATCH',
    body: JSON.stringify({
      name: input.name,
      knowledge_base_id: input.knowledgeBaseId,
      description: input.description,
      configuration: configurationToWire(input.configuration),
    }),
  });
  return mapChatbot(value);
}

export async function listDeployments(signal?: AbortSignal): Promise<Deployment[]> {
  const values = await request<DeploymentWire[]>('/api/v1/deployments', { signal });
  return values.map(mapDeployment);
}

export async function createDeployment(input: {
  chatbotId: string;
  name: string;
  allowedOrigins: string[];
}): Promise<Deployment> {
  const value = await request<DeploymentWire>('/api/v1/deployments', {
    method: 'POST',
    body: JSON.stringify({
      chatbot_id: input.chatbotId,
      name: input.name,
      allowed_origins: input.allowedOrigins,
    }),
  });
  return mapDeployment(value);
}

export async function updateDeployment(deploymentId: string, input: {
  name: string;
  allowedOrigins: string[];
}): Promise<Deployment> {
  const value = await request<DeploymentWire>(`/api/v1/deployments/${deploymentId}`, {
    method: 'PATCH',
    body: JSON.stringify({ name: input.name, allowed_origins: input.allowedOrigins }),
  });
  return mapDeployment(value);
}
