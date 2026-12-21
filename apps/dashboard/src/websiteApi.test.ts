import { afterEach, describe, expect, it, vi } from 'vitest';
import { createWebsiteSource, getDocumentPreview, getWebsitePagePreview, ingestWebsiteSelection, listWebsitePages, listTextDocuments, uploadPdfDocument } from './websiteApi';

const run = {
  id: 'run-1',
  status: 'queued',
  kind: 'discovery',
  page_count: 0,
  failed_count: 0,
  error: null,
  created_at: '2026-11-30T00:00:00Z',
  started_at: null,
  completed_at: null,
};

describe('website ingestion API', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it('creates a source and maps its asynchronous run', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      id: 'source-1',
      knowledge_base_id: 'kb-1',
      base_url: 'https://example.com/',
      status: 'discovering',
      selection_revision: 0,
      configuration: { page_limit: 25, include_paths: '/help/*', exclude_paths: '' },
      page_count: 0,
      selected_page_count: 0,
      last_crawl_at: null,
      last_success_at: null,
      last_error: null,
      latest_run: run,
    }), { status: 202, headers: { 'content-type': 'application/json' } }));
    vi.stubGlobal('fetch', fetchMock);

    const source = await createWebsiteSource('kb-1', 'https://example.com', {
      pageLimit: 25,
      includePaths: '/help/*',
      excludePaths: '',
    });

    expect(source).toMatchObject({ id: 'source-1', status: 'discovering', pageCount: 0 });
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/knowledge-bases/kb-1/website-sources',
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
        headers: expect.not.objectContaining({ 'x-organization-id': expect.anything() }),
      }),
    );
  });

  it('maps discovered pages as excluded unless the backend selected them', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      selection_revision: 3,
      pages: [{
        id: 'page-1',
        title: 'Help',
        url: 'https://example.com/help',
        selected: false,
        status: 'discovered',
        change_kind: 'new',
        updated_at: '2026-11-30T00:00:00Z',
        preview_available: true,
      }],
    }), { status: 200, headers: { 'content-type': 'application/json' } })));

    const result = await listWebsitePages('source-1');

    expect(result.selectionRevision).toBe(3);
    expect(result.pages[0]).toMatchObject({ included: false, status: 'new', previewAvailable: true });
  });

  it('loads and maps the latest scraped page preview', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      page_id: 'page-1',
      title: 'Help',
      url: 'https://example.com/help',
      markdown: '# Help',
      content_hash: 'abc123',
      content_bytes: 6,
      updated_at: '2026-11-30T00:00:00Z',
      truncated: false,
    }), { status: 200, headers: { 'content-type': 'application/json' } }));
    vi.stubGlobal('fetch', fetchMock);

    const result = await getWebsitePagePreview('source-1', 'page-1');

    expect(result).toMatchObject({ pageId: 'page-1', markdown: '# Help', contentBytes: 6 });
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/website-sources/source-1/pages/page-1/preview',
      expect.objectContaining({ headers: { 'content-type': 'application/json' } }),
    );
  });

  it('sends selection and revision through the atomic ingestion endpoint', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      selection_revision: 4,
      run: { ...run, kind: 'ingestion' },
    }), { status: 202, headers: { 'content-type': 'application/json' } }));
    vi.stubGlobal('fetch', fetchMock);

    await ingestWebsiteSelection('source-1', 3, ['page-1']);

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/website-sources/source-1/ingestions',
      expect.objectContaining({
        body: JSON.stringify({ expected_revision: 3, included_page_ids: ['page-1'] }),
      }),
    );
  });

  it('surfaces structured conflict codes', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      detail: { code: 'selection_revision_conflict', message: 'Selection is stale.' },
    }), { status: 409, headers: { 'content-type': 'application/json' } })));

    await expect(ingestWebsiteSelection('source-1', 2, ['page-1'])).rejects.toMatchObject({
      status: 409,
      code: 'selection_revision_conflict',
    });
  });

  it('works without organization configuration', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      selection_revision: 0,
      pages: [],
    }), { status: 200, headers: { 'content-type': 'application/json' } }));
    vi.stubGlobal('fetch', fetchMock);

    await expect(listWebsitePages('source-1')).resolves.toEqual({
      selectionRevision: 0,
      pages: [],
    });
  });

  it('uploads PDFs as multipart form data and maps PDF sources', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      id: 'doc-pdf-1', title: 'Guide', kind: 'pdf', file_name: 'Guide.pdf',
      content_bytes: 2048, page_count: 3, status: 'processing',
      updated_at: '2026-12-02T00:00:00Z', processing_error: null,
    }), { status: 202, headers: { 'content-type': 'application/json' } }));
    vi.stubGlobal('fetch', fetchMock);

    const source = await uploadPdfDocument('kb-1', new File(['%PDF-1.4'], 'Guide.pdf', { type: 'application/pdf' }));

    expect(source).toMatchObject({
      id: 'doc-pdf-1', kind: 'pdf', title: 'Guide', fileName: 'Guide.pdf',
      size: 2048, pageCount: 3, status: 'processing',
    });
    const [path, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(path).toBe('/api/v1/knowledge-bases/kb-1/documents/pdf');
    expect(init.body).toBeInstanceOf(FormData);
    expect(init.headers).not.toHaveProperty('content-type');
  });

  it('maps backend text and PDF documents and extracted previews', async () => {
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify([
        { id: 'doc-text-1', title: 'Policies', kind: 'text', file_name: null, content_bytes: 120, page_count: null, status: 'ready', updated_at: '2026-12-01T00:00:00Z', processing_error: null },
        { id: 'doc-pdf-1', title: 'Guide', kind: 'pdf', file_name: 'Guide.pdf', content_bytes: 2048, page_count: 3, status: 'failed', updated_at: '2026-12-02T00:00:00Z', processing_error: 'This PDF is password-protected.' },
      ]), { status: 200, headers: { 'content-type': 'application/json' } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({
        document_id: 'doc-pdf-1', title: 'Guide', kind: 'pdf', file_name: 'Guide.pdf',
        status: 'ready', markdown: '<!-- page: 1 -->\nText', content_bytes: 12,
        page_count: 3, updated_at: '2026-12-02T00:00:00Z', truncated: false,
      }), { status: 200, headers: { 'content-type': 'application/json' } })));

    const documents = await listTextDocuments('kb-1');
    expect(documents[0]).toMatchObject({ kind: 'text', title: 'Policies', status: 'ready' });
    expect(documents[1]).toMatchObject({
      kind: 'pdf', fileName: 'Guide.pdf', pageCount: 3, status: 'failed',
      processingError: 'This PDF is password-protected.',
    });

    const preview = await getDocumentPreview('doc-pdf-1');
    expect(preview).toMatchObject({ kind: 'pdf', pageCount: 3, truncated: false });
    expect(preview.markdown).toContain('page: 1');
  });
});
