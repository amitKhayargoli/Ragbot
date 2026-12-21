import { ApiError, request } from './apiClient';
import type {
  CrawlOptions,
  CrawlRun,
  DiscoveredPage,
  DocumentPreview,
  DocumentSource,
  KnowledgeBase,
  PdfSource,
  WebsitePagePreview,
  WebsiteSource,
} from './types';

export { ApiError };

interface KnowledgeBaseWire {
  id: string;
  name: string;
  description: string;
  status: string;
  knowledge_version: number;
}

interface CrawlRunWire {
  id: string;
  status: CrawlRun['status'];
  kind: CrawlRun['kind'];
  page_count: number;
  failed_count: number;
  error: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

interface WebsiteSourceWire {
  id: string;
  knowledge_base_id: string;
  base_url: string;
  status: WebsiteSource['status'];
  selection_revision: number;
  configuration: {
    page_limit: number;
    include_paths: string;
    exclude_paths: string;
    extra_urls?: string[];
  };
  page_count: number;
  selected_page_count: number;
  last_crawl_at: string | null;
  last_success_at: string | null;
  last_error: string | null;
  latest_run: CrawlRunWire | null;
}

interface PagesWire {
  selection_revision: number;
  pages: Array<{
    id: string;
    title: string;
    url: string;
    selected: boolean;
    status: 'discovered' | 'missing';
    change_kind: DiscoveredPage['status'];
    updated_at: string;
    preview_available: boolean;
  }>;
}

interface WebsitePagePreviewWire {
  page_id: string;
  title: string;
  url: string;
  markdown: string;
  content_hash: string;
  content_bytes: number;
  updated_at: string;
  truncated: boolean;
}

interface TextDocumentWire {
  id: string;
  title: string;
  kind?: string;
  file_name?: string | null;
  content_bytes: number;
  page_count?: number | null;
  status: string;
  updated_at: string;
  processing_error: string | null;
}

interface DocumentPreviewWire {
  document_id: string;
  title: string;
  kind: string;
  file_name: string | null;
  status: string;
  markdown: string;
  content_bytes: number;
  page_count: number | null;
  updated_at: string;
  truncated: boolean;
}

function mapKnowledgeBase(value: KnowledgeBaseWire): KnowledgeBase {
  return {
    id: value.id,
    name: value.name,
    description: value.description,
    status: value.status,
    knowledgeVersion: value.knowledge_version,
  };
}

function mapRun(value: CrawlRunWire): CrawlRun {
  return {
    id: value.id,
    status: value.status,
    kind: value.kind,
    pageCount: value.page_count,
    failedCount: value.failed_count,
    error: value.error,
    createdAt: value.created_at,
    startedAt: value.started_at,
    completedAt: value.completed_at,
  };
}

function mapSource(value: WebsiteSourceWire): WebsiteSource {
  return {
    id: value.id,
    kind: 'website',
    knowledgeBaseId: value.knowledge_base_id,
    name: new URL(value.base_url).hostname.replace(/^www\./, ''),
    url: value.base_url,
    status: value.status,
    selectionRevision: value.selection_revision,
    pageCount: value.page_count,
    selectedPageCount: value.selected_page_count,
    lastCrawledAt: value.last_crawl_at,
    lastSuccessAt: value.last_success_at,
    error: value.last_error ?? undefined,
    options: {
      pageLimit: value.configuration.page_limit,
      includePaths: value.configuration.include_paths,
      excludePaths: value.configuration.exclude_paths,
      extraUrls: value.configuration.extra_urls ?? [],
    },
    latestRun: value.latest_run ? mapRun(value.latest_run) : null,
  };
}

export async function listKnowledgeBases(signal?: AbortSignal): Promise<KnowledgeBase[]> {
  const values = await request<KnowledgeBaseWire[]>('/api/v1/knowledge-bases', { signal });
  return values.map(mapKnowledgeBase);
}

export async function createKnowledgeBase(name: string): Promise<KnowledgeBase> {
  const value = await request<KnowledgeBaseWire>('/api/v1/knowledge-bases', {
    method: 'POST',
    body: JSON.stringify({ name, description: '' }),
  });
  return mapKnowledgeBase(value);
}

function mapDocumentStatus(status: string): DocumentSource['status'] {
  return status === 'ready' || status === 'failed' ? status : 'processing';
}

function mapTextDocument(value: TextDocumentWire): DocumentSource {
  const status = mapDocumentStatus(value.status);
  if (value.kind === 'pdf') {
    return {
      id: value.id,
      kind: 'pdf',
      title: value.title,
      fileName: value.file_name ?? `${value.title}.pdf`,
      size: value.content_bytes,
      pageCount: value.page_count ?? null,
      status,
      updatedAt: value.updated_at,
      processingError: value.processing_error ?? undefined,
    };
  }
  return {
    id: value.id,
    kind: 'text',
    title: value.title,
    content: '',
    size: value.content_bytes,
    status,
    updatedAt: value.updated_at,
    processingError: value.processing_error ?? undefined,
  };
}

export async function listTextDocuments(knowledgeBaseId: string, signal?: AbortSignal): Promise<DocumentSource[]> {
  const values = await request<TextDocumentWire[]>(`/api/v1/knowledge-bases/${knowledgeBaseId}/documents`, { signal });
  return values.map(mapTextDocument);
}

export async function createTextDocument(knowledgeBaseId: string, title: string, content: string): Promise<DocumentSource> {
  const value = await request<TextDocumentWire>(`/api/v1/knowledge-bases/${knowledgeBaseId}/documents`, {
    method: 'POST',
    body: JSON.stringify({ title, content }),
  });
  return mapTextDocument(value);
}

export async function uploadPdfDocument(knowledgeBaseId: string, file: File): Promise<PdfSource> {
  const body = new FormData();
  body.append('file', file, file.name);
  const value = await request<TextDocumentWire>(`/api/v1/knowledge-bases/${knowledgeBaseId}/documents/pdf`, {
    method: 'POST',
    body,
  });
  const mapped = mapTextDocument(value);
  if (mapped.kind !== 'pdf') throw new Error('The server did not create a PDF source.');
  return mapped;
}

export async function getDocumentPreview(documentId: string, signal?: AbortSignal): Promise<DocumentPreview> {
  const value = await request<DocumentPreviewWire>(`/api/v1/documents/${documentId}/preview`, { signal });
  return {
    documentId: value.document_id,
    title: value.title,
    kind: value.kind === 'pdf' ? 'pdf' : 'text',
    fileName: value.file_name,
    status: value.status,
    markdown: value.markdown,
    contentBytes: value.content_bytes,
    pageCount: value.page_count,
    updatedAt: value.updated_at,
    truncated: value.truncated,
  };
}

export async function deleteTextDocument(documentId: string): Promise<void> {
  await request<void>(`/api/v1/documents/${documentId}`, { method: 'DELETE' });
}

export async function reingestDocument(documentId: string): Promise<void> {
  await request<void>(`/api/v1/documents/${documentId}/reingest`, { method: 'POST', body: '{}' });
}

export async function listWebsiteSources(
  knowledgeBaseId: string,
  signal?: AbortSignal,
): Promise<WebsiteSource[]> {
  const values = await request<WebsiteSourceWire[]>(
    `/api/v1/knowledge-bases/${knowledgeBaseId}/website-sources`,
    { signal },
  );
  return values.map(mapSource);
}

export async function createWebsiteSource(
  knowledgeBaseId: string,
  url: string,
  options: CrawlOptions,
): Promise<WebsiteSource> {
  const value = await request<WebsiteSourceWire>(
    `/api/v1/knowledge-bases/${knowledgeBaseId}/website-sources`,
    {
      method: 'POST',
      body: JSON.stringify({
        url,
        page_limit: options.pageLimit,
        include_paths: options.includePaths,
        exclude_paths: options.excludePaths,
      }),
    },
  );
  return mapSource(value);
}

export async function listWebsitePages(
  sourceId: string,
  signal?: AbortSignal,
): Promise<{ selectionRevision: number; pages: DiscoveredPage[] }> {
  const value = await request<PagesWire>(`/api/v1/website-sources/${sourceId}/pages`, { signal });
  return {
    selectionRevision: value.selection_revision,
    pages: value.pages.map((page) => ({
      id: page.id,
      title: page.title,
      url: page.url,
      included: page.status === 'discovered' && page.selected,
      discoveryStatus: page.status,
      status: page.change_kind,
      modifiedAt: page.updated_at,
      previewAvailable: page.preview_available,
    })),
  };
}

export async function getWebsitePagePreview(
  sourceId: string,
  pageId: string,
  signal?: AbortSignal,
): Promise<WebsitePagePreview> {
  const value = await request<WebsitePagePreviewWire>(
    `/api/v1/website-sources/${sourceId}/pages/${pageId}/preview`,
    { signal },
  );
  return {
    pageId: value.page_id,
    title: value.title,
    url: value.url,
    markdown: value.markdown,
    contentHash: value.content_hash,
    contentBytes: value.content_bytes,
    updatedAt: value.updated_at,
    truncated: value.truncated,
  };
}

export async function rediscoverWebsite(sourceId: string): Promise<CrawlRun> {
  return mapRun(await request<CrawlRunWire>(
    `/api/v1/website-sources/${sourceId}/discoveries`,
    { method: 'POST', body: '{}' },
  ));
}

export async function ingestWebsiteSelection(
  sourceId: string,
  expectedRevision: number,
  includedPageIds: string[],
): Promise<{ selectionRevision: number; run: CrawlRun }> {
  const value = await request<{ selection_revision: number; run: CrawlRunWire }>(
    `/api/v1/website-sources/${sourceId}/ingestions`,
    {
      method: 'POST',
      body: JSON.stringify({
        expected_revision: expectedRevision,
        included_page_ids: includedPageIds,
      }),
    },
  );
  return { selectionRevision: value.selection_revision, run: mapRun(value.run) };
}

export async function getCrawlRun(sourceId: string, runId: string): Promise<CrawlRun> {
  return mapRun(await request<CrawlRunWire>(
    `/api/v1/website-sources/${sourceId}/crawls/${runId}`,
  ));
}

export async function deleteWebsiteSource(sourceId: string): Promise<void> {
  await request<void>(`/api/v1/website-sources/${sourceId}`, { method: 'DELETE' });
}
