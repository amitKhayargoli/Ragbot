import type { DashboardState, DocumentSource } from './types';

const STORAGE_KEY = 'ragbot.dashboard.prototype.v1';
const now = () => new Date().toISOString();
const id = (prefix: string) => `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;

export const seedState: DashboardState = {
  documents: [
    { id: 'doc-handbook', kind: 'pdf', title: 'Customer support handbook', fileName: 'support-handbook.pdf', size: 2480000, status: 'ready', updatedAt: '2026-11-28T11:20:00.000Z' },
    { id: 'doc-voice', kind: 'text', title: 'Brand voice and response style', content: 'Be warm, direct, and practical. Prefer short answers and link to relevant help content.', status: 'ready', updatedAt: '2026-11-29T05:10:00.000Z' },
  ],
};

function cloneSeed(): DashboardState {
  return structuredClone(seedState);
}

export function loadDashboardState(): DashboardState {
  if (typeof window === 'undefined') return cloneSeed();
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return value ? normalizeState(JSON.parse(value)) : cloneSeed();
  } catch {
    return cloneSeed();
  }
}

export function saveDashboardState(state: DashboardState) {
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
}

export function resetDashboardState() {
  window.localStorage.removeItem(STORAGE_KEY);
  return cloneSeed();
}

function normalizeState(value: unknown): DashboardState {
  if (!value || typeof value !== 'object') return cloneSeed();
  const raw = value as Partial<DashboardState>;
  return {
    documents: Array.isArray(raw.documents) ? raw.documents as DocumentSource[] : [],
  };
}

export function createPdfSource(file: File): DocumentSource {
  return { id: id('pdf'), kind: 'pdf', title: file.name.replace(/\.pdf$/i, ''), fileName: file.name, size: file.size, status: 'processing', updatedAt: now() };
}

export function createTextSource(title: string, content: string): DocumentSource {
  return { id: id('text'), kind: 'text', title, content, status: 'processing', updatedAt: now() };
}

