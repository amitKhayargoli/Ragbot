import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';

const source = {
  id: 'source-1',
  knowledge_base_id: 'kb-1',
  base_url: 'https://example.com/',
  status: 'awaiting_selection',
  selection_revision: 1,
  configuration: { page_limit: 100, include_paths: '', exclude_paths: '' },
  page_count: 1,
  selected_page_count: 0,
  last_crawl_at: null,
  last_success_at: null,
  last_error: null,
  latest_run: null,
};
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
  id: 'deployment-1',
  chatbot_id: 'bot-1',
  knowledge_base_id: 'kb-1',
  name: 'WorldTVGo website',
  public_key: 'public-test-key',
  status: 'active',
  allowed_origins: ['https://worldtvgo.com'],
  created_at: '2026-11-30T00:00:00Z',
  updated_at: '2026-11-30T00:00:00Z',
};

let authenticated = true;
let deploymentWires: typeof deploymentWire[] = [];
let websiteWires: unknown[] = [];
let crawlRunWire: unknown = null;
let pageWires: Array<Record<string, unknown>> = [];
let documentWires: Array<Record<string, unknown>> = [];

function response(value: unknown, status = 200) {
  return new Response(JSON.stringify(value), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

describe('knowledge dashboard', () => {
  beforeEach(() => {
    localStorage.clear();
    authenticated = true;
    deploymentWires = [];
    websiteWires = [source];
    crawlRunWire = null;
    pageWires = [{
      id: 'page-1', title: 'Help', url: 'https://example.com/help',
      selected: false, status: 'discovered', change_kind: 'new',
      updated_at: '2026-11-30T00:00:00Z', preview_available: true,
    }];
    documentWires = [{ id: 'doc-text-1', title: 'Policies', kind: 'text', file_name: null, content_bytes: 120, page_count: null, status: 'ready', updated_at: '2026-12-01T00:00:00Z', processing_error: null }];
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === '/api/v1/chatbots') {
        if (init?.method === 'POST') return Promise.resolve(response(chatbotWire, 201));
        return Promise.resolve(response([chatbotWire]));
      }
      if (url === '/api/v1/deployments') {
        return Promise.resolve(response(deploymentWires));
      }
      if (url === '/api/v1/deployments/deployment-1' && init?.method === 'PATCH') {
        const payload = JSON.parse(String(init.body)) as { name: string; allowed_origins: string[] };
        deploymentWires = [{ ...deploymentWire, name: payload.name, allowed_origins: payload.allowed_origins }];
        return Promise.resolve(response(deploymentWires[0]));
      }
      if (url === '/api/v1/auth/me') {
        if (!authenticated) {
          return Promise.resolve(response({
            detail: { code: 'invalid_session', message: 'Authentication is required.' },
          }, 401));
        }
        return Promise.resolve(response({
          id: 'user-1',
          email: 'owner@example.com',
          full_name: 'Dashboard Owner',
        }));
      }
      if (url === '/api/v1/auth/login') {
        authenticated = true;
        return Promise.resolve(response({
          id: 'user-1',
          email: 'owner@example.com',
          full_name: 'Dashboard Owner',
        }));
      }
      if (url === '/api/v1/auth/logout') {
        authenticated = false;
        return Promise.resolve(new Response(null, { status: 204 }));
      }
      if (url === '/api/v1/knowledge-bases') {
        return Promise.resolve(response([{
          id: 'kb-1',
          name: 'Support knowledge',
          description: '',
          status: 'active',
          knowledge_version: 0,
        }]));
      }
      if (url === '/api/v1/knowledge-bases/kb-1/website-sources') {
        return Promise.resolve(response(websiteWires));
      }
      if (url === '/api/v1/knowledge-bases/kb-1/documents') {
        return Promise.resolve(response(documentWires));
      }
      if (url === '/api/v1/knowledge-bases/kb-1/documents/pdf' && init?.method === 'POST') {
        const file = (init.body as FormData).get('file') as File;
        const wire = {
          id: 'doc-pdf-1', title: file.name.replace(/\.pdf$/i, ''), kind: 'pdf',
          file_name: file.name, content_bytes: file.size, page_count: 2, status: 'ready',
          updated_at: '2026-12-02T00:00:00Z', processing_error: null,
        };
        documentWires = [wire, ...documentWires];
        return Promise.resolve(response(wire, 202));
      }
      if (url === '/api/v1/documents/doc-pdf-1/preview') {
        return Promise.resolve(response({
          document_id: 'doc-pdf-1', title: 'Guide', kind: 'pdf', file_name: 'Guide.pdf',
          status: 'ready', markdown: '<!-- page: 1 -->\nExtracted PDF guidance.',
          content_bytes: 30, page_count: 2, updated_at: '2026-12-02T00:00:00Z', truncated: false,
        }));
      }
      if (url === '/api/v1/website-sources/source-1/crawls/run-1') {
        return Promise.resolve(response(crawlRunWire));
      }
      if (url === '/api/v1/website-sources/source-1/pages') {
        return Promise.resolve(response({
          selection_revision: 1,
          pages: pageWires,
        }));
      }
      if (url === '/api/v1/website-sources/source-1/pages/page-1/preview') {
        return Promise.resolve(response({
          page_id: 'page-1',
          title: 'Help',
          url: 'https://example.com/help',
          markdown: '# Help\n\nScraped support text.',
          content_hash: 'abc123',
          content_bytes: 30,
          updated_at: '2026-11-30T00:00:00Z',
          truncated: false,
        }));
      }
      return Promise.resolve(response({ detail: 'Unexpected test request.' }, 500));
    }));
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it('loads backend websites and keeps new pages excluded until reviewed', async () => {
    render(<MemoryRouter initialEntries={['/knowledge/websites']}><App /></MemoryRouter>);

    expect(await screen.findByRole('heading', { name: 'Website sources', level: 1 })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Review pages' })).toBeInTheDocument();
    const [checkbox] = await screen.findAllByRole('checkbox', { name: 'Include Help' });
    expect(checkbox).not.toBeChecked();
    expect(screen.getByRole('button', { name: 'Save & ingest' })).toBeDisabled();
    fireEvent.click(checkbox);
    expect(screen.getByRole('button', { name: 'Save & ingest' })).toBeEnabled();
  });

  it('shows crawled pages and progress while discovery continues', async () => {
    crawlRunWire = {
      id: 'run-1', kind: 'discovery', status: 'processing', page_count: 1,
      failed_count: 0, error: null, created_at: '2026-11-30T00:00:00Z',
      started_at: '2026-11-30T00:00:00Z', completed_at: null,
    };
    websiteWires = [{ ...source, status: 'discovering', latest_run: crawlRunWire }];

    render(<MemoryRouter initialEntries={['/knowledge/websites']}><App /></MemoryRouter>);

    expect(await screen.findByText('1 page crawled')).toBeInTheDocument();
    expect((await screen.findAllByText('Help')).length).toBeGreaterThan(0);
    expect(screen.queryByText('No pages discovered')).not.toBeInTheDocument();
    expect(screen.getAllByRole('checkbox', { name: 'Include Help' })[0]).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Save & ingest' })).toBeDisabled();

    crawlRunWire = { ...(crawlRunWire as object), page_count: 2 };
    pageWires = [
      ...pageWires,
      {
        id: 'page-2', title: 'About', url: 'https://example.com/about',
        selected: false, status: 'discovered', change_kind: 'new',
        updated_at: '2026-11-30T00:00:00Z', preview_available: true,
      },
    ];
    fireEvent(document, new Event('visibilitychange'));
    expect(await screen.findByText('2 pages crawled')).toBeInTheDocument();
    expect((await screen.findAllByText('About')).length).toBeGreaterThan(0);
  });

  it('renders both document ingestion actions', async () => {
    render(<MemoryRouter initialEntries={['/knowledge/documents']}><App /></MemoryRouter>);
    await vi.waitFor(() => expect(screen.getByRole('button', { name: 'Add text' })).toBeEnabled());
    expect(screen.getByRole('button', { name: 'Upload PDF' })).toBeEnabled();
    expect((await screen.findAllByText('Support knowledge')).length).toBeGreaterThan(0);
  });

  it('uploads a PDF to the backend and previews its extracted text', async () => {
    render(<MemoryRouter initialEntries={['/knowledge/documents']}><App /></MemoryRouter>);
    await vi.waitFor(() => expect(screen.getByRole('button', { name: 'Upload PDF' })).toBeEnabled());

    fireEvent.click(screen.getByRole('button', { name: 'Upload PDF' }));
    const input = document.querySelectorAll('input[type="file"]');
    const file = new File(['%PDF-1.4 fake'], 'Guide.pdf', { type: 'application/pdf' });
    fireEvent.change(input[input.length - 1]!, { target: { files: [file] } });
    fireEvent.click(await screen.findByRole('button', { name: 'Add 1 PDF' }));

    expect(await screen.findAllByText('Guide')).not.toHaveLength(0);
    const uploadCall = (fetch as unknown as { mock: { calls: Array<[string, RequestInit]> } }).mock.calls
      .find(([path]) => path === '/api/v1/knowledge-bases/kb-1/documents/pdf');
    expect(uploadCall?.[1].body).toBeInstanceOf(FormData);
    expect(uploadCall?.[1].headers).not.toHaveProperty('content-type');

    fireEvent.click(await screen.findByRole('button', { name: 'Preview Guide' }));
    expect(await screen.findByRole('heading', { name: 'Extracted content' })).toBeInTheDocument();
    expect(await screen.findByText('Extracted PDF guidance.')).toBeInTheDocument();
  });

  it('previews scraped content in readable and raw views', async () => {
    render(<MemoryRouter initialEntries={['/knowledge/websites']}><App /></MemoryRouter>);

    fireEvent.click(await screen.findByRole('button', { name: 'Preview Help' }));

    expect(await screen.findByRole('heading', { name: 'Latest scraped content' })).toBeInTheDocument();
    expect(await screen.findByText('Scraped support text.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('tab', { name: 'Raw' }));
    expect(screen.getByLabelText('Raw scraped content')).toHaveTextContent('# Help Scraped support text.');
  });

  it('lists chatbots with their knowledge base and creates one against the selected knowledge base', async () => {
    render(<MemoryRouter initialEntries={['/chatbots']}><App /></MemoryRouter>);

    expect(await screen.findByRole('heading', { name: 'Chatbots', level: 1 })).toBeInTheDocument();
    expect(await screen.findByText('WorldTVGo helper')).toBeInTheDocument();
    expect(screen.getAllByText('Support knowledge').length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole('button', { name: 'New chatbot' }));
    fireEvent.change(screen.getByLabelText(/Chatbot name/), { target: { value: 'MiravoStream helper' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create chatbot' }));

    await vi.waitFor(() => {
      const call = (fetch as unknown as { mock: { calls: Array<[string, RequestInit]> } }).mock.calls
        .find(([path, options]) => path === '/api/v1/chatbots' && options?.method === 'POST');
      expect(call).toBeTruthy();
      expect(JSON.parse(String(call![1].body))).toMatchObject({
        name: 'MiravoStream helper',
        knowledge_base_id: 'kb-1',
      });
    });
  });

  it('opens and copies the deployed chatbot link', async () => {
    deploymentWires = [deploymentWire];
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    });

    render(<MemoryRouter initialEntries={['/chatbots']}><App /></MemoryRouter>);

    const open = await screen.findByRole('link', { name: 'Open chatbot' });
    expect(open).toHaveAttribute(
      'href',
      'http://localhost:5174/widget/?bot=public-test-key',
    );
    expect(open).toHaveAttribute('target', '_blank');

    fireEvent.click(screen.getByRole('button', { name: 'Copy link' }));
    await vi.waitFor(() => {
      expect(writeText).toHaveBeenCalledWith(
        'http://localhost:5174/widget/?bot=public-test-key',
      );
    });
    expect(await screen.findByText('Chatbot link copied.')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Copy embed code' }));
    await vi.waitFor(() => {
      expect(writeText).toHaveBeenCalledWith(
        '<script type="module" src="http://localhost:5174/widget/embed.js" data-ragbot-key="public-test-key" data-ragbot-theme="light"></script>',
      );
    });
  });

  it('edits an existing deployment origin without replacing its public key', async () => {
    deploymentWires = [deploymentWire];
    render(<MemoryRouter initialEntries={['/chatbots']}><App /></MemoryRouter>);

    fireEvent.click(await screen.findByRole('button', { name: 'Edit origins' }));
    const origins = screen.getByRole('textbox', { name: 'Allowed origins' });
    expect(origins).toHaveValue('https://worldtvgo.com');
    fireEvent.change(origins, { target: { value: 'https://worldtvgo.com\nhttps://chat.example.com' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save origins' }));

    await vi.waitFor(() => expect(screen.getByText('Deployment origins updated.')).toBeInTheDocument());
    expect(deploymentWires[0]).toMatchObject({
      public_key: 'public-test-key',
      allowed_origins: ['https://worldtvgo.com', 'https://chat.example.com'],
    });
  });

  it('shows the login screen and enters the dashboard after authentication', async () => {
    authenticated = false;

    render(<MemoryRouter initialEntries={['/knowledge']}><App /></MemoryRouter>);

    expect(await screen.findByRole('heading', { name: 'Sign in to Ragbot' })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Email address/), { target: { value: 'owner@example.com' } });
    fireEvent.change(screen.getByLabelText(/Password/), { target: { value: 'secret password' } });
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(await screen.findByRole('heading', { name: 'Teach Ragbot what matters' })).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith('/api/v1/auth/login', expect.objectContaining({
      method: 'POST',
      credentials: 'include',
      body: JSON.stringify({ email: 'owner@example.com', password: 'secret password' }),
    }));
  });
});
