// Display helpers for the text of an idea. Ideas from Discover were stored with the evidence
// references the ideator cited, for example "... reviews [card_da0cb853#c2].", and as one long
// line with labelled parts ("Target user: ...", "Core features: ..."). Neither is meant to be
// read as is, so the text is cleaned and split up for display only. The stored text is unchanged.

/** One "[card_<id>#c<chunk>]" reference, or several in one pair of brackets, with the space before it. */
const EVIDENCE_REF = /\s*\[card_[A-Za-z0-9]+#c\d+(?:\s*[,;]\s*card_[A-Za-z0-9]+#c\d+)*\]/g;

/** The labels orchestrator/discover.py writes into a generated idea's text, in that order. */
export const IDEA_TEXT_LABELS = ['Target user', 'Core features', 'Complaints it answers', 'Estimated build effort'] as const;

/** Parts whose value is a "; "-separated list. */
const LIST_LABELS: ReadonlySet<string> = new Set(['Core features', 'Complaints it answers']);

const LABELLED_PART = new RegExp(`(?:^|\\s)(${IDEA_TEXT_LABELS.join('|')}):\\s*`, 'g');

export interface IdeaTextPart {
  label: string;
  /** The part's text without the label and the closing full stop. */
  value: string;
  /** The entries of a list part. Empty for other parts, or a list of one. */
  items: string[];
}

export interface IdeaText {
  /** The text before the first labelled part: the pitch. For plain text, all of it. */
  summary: string;
  parts: IdeaTextPart[];
}

/** Remove the bracketed evidence references from text meant for display. */
export function stripEvidenceRefs(text: string): string {
  return text.replace(EVIDENCE_REF, '');
}

function withoutFinalStop(text: string): string {
  return text.trim().replace(/\.$/, '').trim();
}

/**
 * Split an idea's text into its pitch and its labelled parts. Text without the labels, such as an
 * idea the user typed, comes back whole as the summary with no parts.
 */
export function parseIdeaText(raw: string): IdeaText {
  const text = stripEvidenceRefs(raw).trim();
  const matches = [...text.matchAll(LABELLED_PART)];
  const first = matches[0];
  if (!first) return { summary: text, parts: [] };
  const parts = matches.map((match, index) => {
    const label = match[1] ?? '';
    const start = match.index + match[0].length;
    const end = matches[index + 1]?.index ?? text.length;
    const value = withoutFinalStop(text.slice(start, end));
    const items = LIST_LABELS.has(label) ? value.split(/\s*;\s*/).map(withoutFinalStop).filter(Boolean) : [];
    return { label, value, items: items.length > 1 ? items : [] };
  });
  return { summary: text.slice(0, first.index).trim(), parts: parts.filter((part) => part.value !== '') };
}
