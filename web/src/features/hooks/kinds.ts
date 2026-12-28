import * as t from '#texts/hooks';

/** What the form asks for one kind of webhook. */
export interface Kind {
  value: string;
  /** Names of programs and services, the same in every language. */
  name: string;
  /** Whether it is the JSON for programs, with everything that can be chosen about that. */
  isProgram?: boolean;
  urlHint: string;
  /** The address that is meant when the field is empty. */
  usualUrl?: string;
  /** What the secret is: it signs requests, or it is a token that says who sends. */
  secret?: 'signs' | 'token';
  target?: { label: string; hint: string; placeholder?: string };
  hasThread?: boolean;
  hasLogin?: boolean;
  builds?: boolean;
  /** It hears of pushes and nothing else. */
  onlyPushes?: boolean;
}

const program = { isProgram: true, urlHint: t.urlHint, secret: 'signs' } as const;
const chat = { urlHint: t.chatUrlHint } as const;

export const KINDS: Kind[] = [
  { value: 'forgejo', name: 'Forgejo', ...program },
  { value: 'gitea', name: 'Gitea', ...program },
  { value: 'gogs', name: 'Gogs', ...program },
  { value: 'slack', name: 'Slack', ...chat },
  { value: 'discord', name: 'Discord', ...chat, hasThread: true },
  {
    value: 'telegram',
    name: 'Telegram',
    urlHint: t.usualUrlHint,
    usualUrl: 'https://api.telegram.org',
    secret: 'token',
    target: { label: t.chat, hint: t.chatHint, placeholder: '-1001234567890' },
    hasThread: true,
  },
  { value: 'msteams', name: 'Microsoft Teams', ...chat },
  {
    value: 'matrix',
    name: 'Matrix',
    urlHint: t.matrixUrlHint,
    secret: 'token',
    target: { label: t.room, hint: t.roomHint, placeholder: '!room:example.org' },
  },
  { value: 'dingtalk', name: 'DingTalk', ...chat, secret: 'signs' },
  { value: 'feishu', name: 'Feishu', ...chat, secret: 'signs' },
  { value: 'wechatwork', name: 'WeCom', ...chat },
  {
    value: 'packagist',
    name: 'Packagist',
    urlHint: t.usualUrlHint,
    usualUrl: 'https://packagist.org',
    secret: 'token',
    target: { label: t.targetPackage, hint: t.packageHint, placeholder: 'https://' },
    hasLogin: true,
    onlyPushes: true,
  },
  {
    value: 'sourcehut_builds',
    name: 'SourceHut',
    urlHint: t.usualUrlHint,
    usualUrl: 'https://builds.sr.ht',
    secret: 'token',
    builds: true,
    onlyPushes: true,
  },
];

/** The facts about a kind. One that this page does not know yet is a program. */
export const kindOf = (value: string | undefined): Kind =>
  KINDS.find((kind) => kind.value === value) ?? KINDS[0]!;
