export type InlineSegment = {
  text: string;
  bold: boolean;
};

export type MessageBlock =
  | { type: 'paragraph'; content: string }
  | { type: 'list'; ordered: boolean; items: string[] };

export function parseInlineFormatting(content: string): InlineSegment[] {
  const segments: InlineSegment[] = [];
  const pattern = /\*\*(.+?)\*\*/g;
  let cursor = 0;
  for (const match of content.matchAll(pattern)) {
    const index = match.index ?? 0;
    if (index > cursor) segments.push({ text: content.slice(cursor, index), bold: false });
    segments.push({ text: match[1] ?? '', bold: true });
    cursor = index + match[0].length;
  }
  if (cursor < content.length) segments.push({ text: content.slice(cursor), bold: false });
  return segments.length ? segments : [{ text: content, bold: false }];
}

export function parseAssistantMessage(content: string): MessageBlock[] {
  const blocks: MessageBlock[] = [];
  let paragraph: string[] = [];

  const flushParagraph = () => {
    if (!paragraph.length) return;
    blocks.push({ type: 'paragraph', content: paragraph.join('\n') });
    paragraph = [];
  };

  for (const line of content.replace(/\r\n/g, '\n').split('\n')) {
    const bullet = line.match(/^\s*[-*]\s+(.+)$/);
    const numbered = line.match(/^\s*\d+[.)]\s+(.+)$/);
    const listItem = bullet?.[1] ?? numbered?.[1];
    if (listItem !== undefined) {
      flushParagraph();
      const ordered = Boolean(numbered);
      const previous = blocks.at(-1);
      if (previous?.type === 'list' && previous.ordered === ordered) {
        previous.items.push(listItem);
      } else {
        blocks.push({ type: 'list', ordered, items: [listItem] });
      }
      continue;
    }
    if (!line.trim()) {
      flushParagraph();
      continue;
    }
    paragraph.push(line);
  }
  flushParagraph();
  return blocks;
}
