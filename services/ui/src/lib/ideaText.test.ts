import { describe, expect, it } from 'vitest';

import { parseIdeaText, stripEvidenceRefs } from './ideaText';

describe('stripEvidenceRefs', () => {
  it('removes bracketed evidence references and the space before them', () => {
    expect(stripEvidenceRefs('Teams want automated reviews of pull requests [card_da0cb853#c2].')).toBe(
      'Teams want automated reviews of pull requests.',
    );
    expect(stripEvidenceRefs('Slow queues [card_a1#c0] [card_B2#c13] and lost questions [card_ff#c1]; more')).toBe(
      'Slow queues and lost questions; more',
    );
    expect(stripEvidenceRefs('Two at once [card_a1#c0, card_b2#c3].')).toBe('Two at once.');
  });

  it('leaves other brackets and plain text alone', () => {
    expect(stripEvidenceRefs('A queue [beta] for office hours.')).toBe('A queue [beta] for office hours.');
    expect(stripEvidenceRefs('Cites [hn-4411#c0] and [card_#c1].')).toBe('Cites [hn-4411#c0] and [card_#c1].');
    expect(stripEvidenceRefs('')).toBe('');
  });
});

describe('parseIdeaText', () => {
  it('splits a generated idea into its pitch and labelled parts', () => {
    const text =
      'Reviews pull requests for small teams [card_da0cb853#c2]. Target user: small dev teams. ' +
      'Core features: review bot; style checks [card_77#c1]; weekly digest. ' +
      'Complaints it answers: reviews take days [card_da0cb853#c2]. Estimated build effort: about 120 hours.';
    expect(parseIdeaText(text)).toEqual({
      summary: 'Reviews pull requests for small teams.',
      parts: [
        { label: 'Target user', value: 'small dev teams', items: [] },
        { label: 'Core features', value: 'review bot; style checks; weekly digest', items: ['review bot', 'style checks', 'weekly digest'] },
        { label: 'Complaints it answers', value: 'reviews take days', items: [] },
        { label: 'Estimated build effort', value: 'about 120 hours', items: [] },
      ],
    });
  });

  it('keeps parts that are missing out, and copes with no pitch', () => {
    expect(parseIdeaText('Target user: flatmates. Estimated build effort: about 40 hours.')).toEqual({
      summary: '',
      parts: [
        { label: 'Target user', value: 'flatmates', items: [] },
        { label: 'Estimated build effort', value: 'about 40 hours', items: [] },
      ],
    });
  });

  it('returns plain text whole, without parts', () => {
    const typed = 'A shared queue for office hours. Students join from their phone.';
    expect(parseIdeaText(typed)).toEqual({ summary: typed, parts: [] });
    // A label word inside a sentence is not a labelled part.
    expect(parseIdeaText('Our target user: anyone.').parts).toEqual([]);
  });
});
