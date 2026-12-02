import { beforeEach, describe, expect, it } from 'vitest';
import { createPdfSource, createTextSource, loadDashboardState, resetDashboardState, saveDashboardState, seedState } from './mockRepository';

describe('mock knowledge repository', () => {
  beforeEach(() => localStorage.clear());

  it('loads seeded documents and persists user changes', () => {
    const seeded = loadDashboardState();
    expect(seeded.documents).toHaveLength(seedState.documents.length);
    const changed = { ...seeded, documents: [] };
    saveDashboardState(changed);
    expect(loadDashboardState().documents).toEqual([]);
  });

  it('restores a fresh seeded state', () => {
    saveDashboardState({ documents: [] });
    const reset = resetDashboardState();
    expect(reset.documents[0]?.title).toBe('Customer support handbook');
    reset.documents[0]!.title = 'Changed';
    expect(resetDashboardState().documents[0]?.title).toBe('Customer support handbook');
  });

  it('creates metadata-only PDFs and pasted text sources', () => {
    const file = new File(['pdf'], 'Guide.pdf', { type: 'application/pdf' });
    const pdf = createPdfSource(file);
    const text = createTextSource('Returns', 'Returns are accepted within thirty days.');
    expect(pdf.kind).toBe('pdf');
    expect(pdf).not.toHaveProperty('content');
    expect(text.kind).toBe('text');
    expect(text.status).toBe('processing');
  });

});
