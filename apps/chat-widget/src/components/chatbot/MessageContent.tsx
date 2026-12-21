import { parseAssistantMessage, parseInlineFormatting, parseInlineLinks } from '../../messageFormat';

function InlineContent({ content }: { content: string }) {
  return parseInlineFormatting(content).map((segment, index) => {
    const text = parseInlineLinks(segment.text).map((link, linkIndex) => (
      link.href
        ? <a key={linkIndex} href={link.href} target="_blank" rel="noopener noreferrer">{link.text}</a>
        : link.text
    ));
    return segment.bold ? <strong key={index}>{text}</strong> : <span key={index}>{text}</span>;
  });
}

export function MessageContent({ content }: { content: string }) {
  return (
    <div className="rbt-rich-text">
      {parseAssistantMessage(content).map((block, index) => {
        if (block.type === 'paragraph') {
          return <p key={index}><InlineContent content={block.content} /></p>;
        }
        const List = block.ordered ? 'ol' : 'ul';
        return (
          <List key={index}>
            {block.items.map((item, itemIndex) => (
              <li key={itemIndex}><InlineContent content={item} /></li>
            ))}
          </List>
        );
      })}
    </div>
  );
}
