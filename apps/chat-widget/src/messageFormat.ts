export type InlineSegment = {
  text: string;
  bold: boolean;
};

export type LinkSegment = {
  text: string;
  href?: string;
};

const INLINE_LINK = /\[([^\]]+)\]\((https?:\/\/[^\s)]+|mailto:[^\s)]+)\)|https?:\/\/[^\s<>()]+|[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi;

export function parseInlineLinks(content: string): LinkSegment[] {
  const segments: LinkSegment[] = [];
  let cursor = 0;
  for (const match of content.matchAll(INLINE_LINK)) {
    const index = match.index ?? 0;
    if (index > cursor) segments.push({ text: content.slice(cursor, index) });
    if (match[1] && match[2]) {
      segments.push({ text: match[1], href: match[2] });
    } else {
      const raw = match[0];
      const value = raw.replace(/[.,!?;:]+$/, '');
      segments.push({ text: value, href: value.includes('@') && !value.startsWith('http') ? `mailto:${value}` : value });
      if (value.length < raw.length) segments.push({ text: raw.slice(value.length) });
    }
    cursor = index + match[0].length;
  }
  if (cursor < content.length) segments.push({ text: content.slice(cursor) });
  return segments.length ? segments : [{ text: content }];
}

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
