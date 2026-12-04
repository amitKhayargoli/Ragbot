import { parseAssistantMessage, parseInlineFormatting } from '../../messageFormat';

function InlineContent({ content }: { content: string }) {
  return parseInlineFormatting(content).map((segment, index) => (
    segment.bold
      ? <strong key={index}>{segment.text}</strong>
      : segment.text
  ));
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
