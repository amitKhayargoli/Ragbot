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

let authenticated = true;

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
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === '/api/v1/chatbots') {
        if (init?.method === 'POST') return Promise.resolve(response(chatbotWire, 201));
        return Promise.resolve(response([chatbotWire]));
      }
      if (url === '/api/v1/deployments') {
        return Promise.resolve(response([]));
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
        return Promise.resolve(response([source]));
      }
      if (url === '/api/v1/website-sources/source-1/pages') {
        return Promise.resolve(response({
          selection_revision: 1,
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

  it('renders both document ingestion actions', async () => {
    render(<MemoryRouter initialEntries={['/knowledge/documents']}><App /></MemoryRouter>);
    expect(await screen.findByRole('button', { name: 'Add text' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Upload PDF' })).toBeEnabled();
    expect((await screen.findAllByText('Support knowledge')).length).toBeGreaterThan(0);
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
