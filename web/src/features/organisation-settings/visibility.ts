/** What it means whether an organisation is public. */
export const VISIBILITIES = [
  {
    value: 'private',
    words: 'Private',
    hint: 'Only its members and the administrators of this server see its page. A public repository in it is still public.',
  },
  {
    value: 'public',
    words: 'Public',
    hint: 'Everybody sees its page and its public repositories. Private repositories stay private.',
  },
];
