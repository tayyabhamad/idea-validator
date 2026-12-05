import { parseIdeaText } from '../lib/ideaText';

/**
 * The text of an idea for reading: evidence references removed and, for an idea Discover wrote,
 * the labelled parts (target user, core features, ...) shown as a short definition list.
 */
export function IdeaText({ text }: { text: string }) {
  const { summary, parts } = parseIdeaText(text);
  if (parts.length === 0) return <p className="idea-text">{summary}</p>;
  return (
    <div className="idea-text-parts">
      {summary && <p className="idea-text">{summary}</p>}
      <dl className="idea-parts">
        {parts.map((part, index) => (
          <div key={`${index}-${part.label}`} className="idea-part">
            <dt>{part.label}</dt>
            <dd>
              {part.items.length > 0 ? (
                <ul>
                  {part.items.map((item, itemIndex) => (
                    <li key={`${itemIndex}-${item}`}>{item}</li>
                  ))}
                </ul>
              ) : (
                part.value
              )}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
