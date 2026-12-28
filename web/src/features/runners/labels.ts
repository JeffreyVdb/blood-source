/** The labels in a field: people put commas or blanks between them, and none twice. */
export const labelsIn = (text: string) => [...new Set(text.split(/[\s,]+/).filter(Boolean))];
