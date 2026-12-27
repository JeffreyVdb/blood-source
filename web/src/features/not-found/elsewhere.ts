/** Addresses of Forgejo whose page is another one here: one milestone, and choosing a template. */
export function elsewhere(path: string, query = ''): string | undefined {
  const milestone = /^(\/[^/]+\/[^/]+)\/milestone\/(\d+)\/?$/.exec(path);
  if (milestone) return `${milestone[1]}/issues?milestone=${milestone[2]}`;
  const choose = /^(\/[^/]+\/[^/]+\/issues\/new)\/choose\/?$/.exec(path);
  return choose ? `${choose[1]}${query}` : undefined;
}
