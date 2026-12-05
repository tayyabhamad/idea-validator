import { parseIdeaText } from '../lib/ideaText';

/**
 * Ideas Discover stored before 5 December carry the Ideator's own guess at the hours. The verdict
 * uses the feasibility scorer's estimate instead (shown at the feasibility gate), so the guess is
 * not shown: two different hour figures on one page read as a contradiction.
 */
const HIDDEN_PARTS: ReadonlySet<string> = new Set(['Estimated build effort']);

/**
 * The text of an idea for reading: evidence references removed and, for an idea Discover wrote,
 * the labelled parts (target user, core features, ...) shown as a short definition list.
 */
export function IdeaText({ text }: { text: string }) {
  const parsed = parseIdeaText(text);
  const summary = parsed.summary;
  const parts = parsed.parts.filter((part) => !HIDDEN_PARTS.has(part.label));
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
