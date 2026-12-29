import * as t from '#texts/background-work';

/** What the server does by itself, in words. The kinds are in server/src/tasks/kinds.blood. */
const KINDS: Partial<Record<string, { name: string; about: string }>> = {
  cleanup: { name: t.cleanup, about: t.cleanupAbout },
  'large-files': { name: t.largeFiles, about: t.largeFilesAbout },
  'unused-files': { name: t.unusedFiles, about: t.unusedFilesAbout },
  attachments: { name: t.attachments, about: t.attachmentsAbout },
  'history-sizes': { name: t.historySizes, about: t.historySizesAbout },
  'pack-all': { name: t.packAll, about: t.packAllAbout },
  'webhook.deliver': { name: t.webhook, about: t.webhookAbout },
  'merge.hold': { name: t.hold, about: t.holdAbout },
  'merge.follow': { name: t.follow, about: t.followAbout },
  'merge.files': { name: t.files, about: t.filesAbout },
  'merge.auto': { name: t.auto, about: t.autoAbout },
  'merge.sweep': { name: t.sweep, about: t.sweepAbout },
  'actions.advance': { name: t.advance, about: t.advanceAbout },
  'actions.due': { name: t.scheduled, about: t.scheduledAbout },
  'actions.deadlines': { name: t.deadlines, about: t.deadlinesAbout },
  'artifact.store': { name: t.artifact, about: t.artifactAbout },
};

/** One that has no words here, such as that of a newer server, goes by its own name. */
export const kindInWords = (kind: string): { name: string; about?: string } =>
  (Object.hasOwn(KINDS, kind) ? KINDS[kind] : undefined) ?? { name: kind };

/** The minutes of `@every 5m` or `@every 1h`, or nothing if it is another rule or not a whole number. */
export function minutesOf(rule: string): number | undefined {
  const parts = /^@every (?=\d)(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$/.exec(rule);
  if (!parts) return undefined;
  const [hours, minutes, seconds] = parts.slice(1).map((part) => Number(part ?? 0));
  const all = (hours ?? 0) * 60 + (minutes ?? 0) + (seconds ?? 0) / 60;
  return Number.isInteger(all) && all > 0 ? all : undefined;
}
