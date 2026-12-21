export type SourceStatus =
  | 'discovering'
  | 'awaiting_selection'
  | 'queued'
  | 'processing'
  | 'ready'
  | 'failed';

export type RunStatus = 'queued' | 'claimed' | 'processing' | 'completed' | 'failed';
export type RunKind = 'discovery' | 'ingestion';

export interface KnowledgeBase {
  id: string;
  name: string;
  description: string;
  status: string;
  knowledgeVersion: number;
}

export interface CrawlOptions {
  pageLimit: number;
  includePaths: string;
  excludePaths: string;
  extraUrls?: string[];
}

export interface CrawlRun {
  id: string;
  status: RunStatus;
  kind: RunKind;
  pageCount: number;
  failedCount: number;
  error: string | null;
  createdAt: string;
  startedAt: string | null;
  completedAt: string | null;
}

export interface DiscoveredPage {
  id: string;
  title: string;
  url: string;
  status: 'new' | 'changed' | 'unchanged' | 'missing';
  discoveryStatus: 'discovered' | 'missing';
  included: boolean;
  modifiedAt: string;
  previewAvailable: boolean;
}

export interface WebsitePagePreview {
  pageId: string;
  title: string;
  url: string;
  markdown: string;
  contentHash: string;
  contentBytes: number;
  updatedAt: string;
  truncated: boolean;
}

export interface WebsiteSource {
  id: string;
  kind: 'website';
  knowledgeBaseId: string;
  name: string;
  url: string;
  status: SourceStatus;
  selectionRevision: number;
  pageCount: number;
  selectedPageCount: number;
  lastCrawledAt: string | null;
  lastSuccessAt: string | null;
  error?: string;
  options: CrawlOptions;
  latestRun: CrawlRun | null;
}

export interface PdfSource {
  id: string;
  kind: 'pdf';
  title: string;
  fileName: string;
  size: number;
  pageCount?: number | null;
  processingError?: string;
  status: 'ready' | 'processing' | 'failed';
  updatedAt: string;
}

export interface TextSource {
  id: string;
  kind: 'text';
  title: string;
  content: string;
  size?: number;
  processingError?: string;
  status: 'ready' | 'processing' | 'failed';
  updatedAt: string;
}

export type DocumentSource = PdfSource | TextSource;

export interface DocumentPreview {
  documentId: string;
  title: string;
  kind: 'pdf' | 'text';
  fileName: string | null;
  status: string;
  markdown: string;
  contentBytes: number;
  pageCount: number | null;
  updatedAt: string;
  truncated: boolean;
}

export interface DashboardState {
  documents: DocumentSource[];
}

export interface ChatbotConfiguration {
  theme: 'light' | 'dark';
  systemPrompt: string;
  welcomeMessage: string;
  fallbackMessage: string;
  temperature: number;
  maxOutputTokens: number;
}

export interface Chatbot {
  id: string;
  name: string;
  description: string;
  status: string;
  knowledgeBaseId: string | null;
  configuration: ChatbotConfiguration;
  createdAt: string;
  updatedAt: string;
}

export interface Deployment {
  id: string;
  chatbotId: string;
  knowledgeBaseId: string;
  name: string;
  publicKey: string;
  status: string;
  allowedOrigins: string[];
  createdAt: string;
  updatedAt: string;
}
