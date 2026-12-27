import * as t from '#texts/licence';

/** A rule of a licence in words. `detail` says when it applies. */
export interface Rule {
  words: string;
  detail?: string;
}

/** The words for the codes that the server sends: docs/WEB.md. */
export const RULES: Record<'may' | 'must' | 'not', Record<string, Rule>> = {
  may: {
    commercial: { words: t.mayCommercial },
    change: { words: t.mayChange },
    share: { words: t.mayShare },
    private: { words: t.mayPrivate },
    patents: { words: t.mayPatents },
    'in-others': { words: t.mayInOthers },
    'later-licence': { words: t.mayLaterLicence },
  },
  must: {
    notice: { words: t.mustNotice },
    'notice-in-source': { words: t.mustNoticeInSource, detail: t.mustNoticeInSourceWhen },
    'licence-text': { words: t.mustLicenceText },
    'licence-text-or-link': { words: t.mustLicenceTextOrLink },
    'state-changes': { words: t.mustStateChanges },
    'describe-changes': { words: t.mustDescribeChanges },
    'notice-file': { words: t.mustNoticeFile },
    'same-licence': { words: t.mustSameLicence, detail: t.mustSameLicenceWhen },
    'same-licence-files': { words: t.mustSameLicenceFiles, detail: t.mustSameLicenceFilesWhen },
    'same-licence-library': {
      words: t.mustSameLicenceLibrary,
      detail: t.mustSameLicenceLibraryWhen,
    },
    'same-licence-source': { words: t.mustSameLicenceSource },
    'share-alike': { words: t.mustShareAlike },
    'network-source': { words: t.mustNetworkSource },
    'changed-network-source': {
      words: t.mustNetworkSource,
      detail: t.mustNetworkSourceWhenChanged,
    },
    'service-source': { words: t.mustServiceSource, detail: t.mustServiceSourceWhen },
    'share-or-rename': { words: t.mustShareOrRename, detail: t.mustShareOrRenameWhen },
    rename: { words: t.mustRename, detail: t.mustRenameWhen },
    attribution: { words: t.mustAttribution },
    'no-claim': { words: t.mustNoClaim },
    'send-changes': { words: t.mustSendChanges, detail: t.mustSendChangesWhen },
    'protect-others': { words: t.mustProtectOthers },
    'buy-for-more': { words: t.mustBuyForMore },
  },
  not: {
    warranty: { words: t.notWarranty },
    liability: { words: t.notLiability },
    trademarks: { words: t.notTrademarks },
    patents: { words: t.notPatents },
    endorsement: { words: t.notEndorsement },
    production: { words: t.notProduction },
    service: { words: t.notService },
    'licence-keys': { words: t.notLicenceKeys },
    'sell-alone': { words: t.notSellAlone },
  },
};

/** A server that is newer than this page can have a code that is not here. It says more than nothing. */
export const ruleOf = (kind: keyof typeof RULES, code: string): Rule =>
  RULES[kind][code] ?? { words: code };

/** Whether later versions of a licence count too. Other licences than those of GNU have no code. */
export const VERSIONS: Record<string, string> = {
  unsaid: t.versionsUnsaid,
  only: t.versionsOnly,
  'or-later': t.versionsOrLater,
  both: t.versionsBoth,
};
