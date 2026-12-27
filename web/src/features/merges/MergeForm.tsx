import { createSignal, flush, For, Show } from 'solid-js';
import * as fields from '#texts/fields';
import * as t from '#texts/merging';
import { change, forget } from '../../api/page';
import type { MergeData, Method } from '../../api/shapes-merges';
import { repoAddress } from '../../app/addresses';
import { createForm } from '../../app/form';
import { FormError, SelectField, TextArea, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { toast } from '../../design/toast';
import { forgejo } from '../discussion/api';
import { keepPlace } from '../settings/act';
import { hasMessage, type Offer } from './standing';

const METHODS: Record<Method, { words: string; about: string }> = {
  merge: { words: t.byMerge, about: t.byMergeAbout },
  rebase: { words: t.byRebase, about: t.byRebaseAbout },
  'rebase-merge': { words: t.byRebaseMerge, about: t.byRebaseMergeAbout },
  squash: { words: t.bySquash, about: t.bySquashAbout },
  'fast-forward-only': { words: t.byForward, about: t.byForwardAbout },
};
/** Checking and merging a large repository takes a while. */
const LONG_MS = 180_000;

/**
 * Merges, now or once everything is ready. What went wrong stays on the page when the form itself has
 * to go, because somebody else was quicker: the page then shows how things are.
 */
export function MergeForm(props: { data: MergeData; offer?: Offer }) {
  const [isOpen, setOpen] = createSignal(false);
  const [chosen, setChosen] = createSignal<Method>();
  let wants: 'now' | 'later' = 'now';
  let box!: HTMLDivElement;
  const ways = () => props.data.merging.ways;
  const way = () => ways().find(({ method }) => method === chosen()) ?? ways()[0]!;
  /** Waiting comes first where it is possible, and what goes against a rule is never the filled one. */
  const actions = (): ('now' | 'later')[] => {
    const { now = false, later = false } = props.offer ?? {};
    return [...(later ? (['later'] as const) : []), ...(now ? (['now'] as const) : [])];
  };
  const isAgainst = (what: 'now' | 'later') => what === 'now' && Boolean(props.offer?.isForced);
  const words = (what: 'now' | 'later') => {
    if (what === 'later') return t.mergeWhenReady;
    return isAgainst(what) ? t.mergeAnyway : t.mergeNow;
  };
  const open = (yes: boolean) => {
    setOpen(yes);
    flush();
    box.querySelector<HTMLElement>(yes ? 'select, input, button' : 'button')?.focus();
  };

  const { busy, at, submit } = createForm<'method' | 'merge-title' | 'merge-text' | 'delete'>({
    check: (values) =>
      hasMessage(way().method) && !values['merge-title']?.trim()
        ? { at: 'merge-title', text: t.enterTitle }
        : undefined,
    send: async (values) => {
      const { data, offer } = props;
      const { repo, merge } = data;
      const back = keepPlace();
      const { method } = way();
      const what = wants;
      try {
        await change(
          'POST',
          `${forgejo(repo)}/pulls/${merge.number}/merge`,
          {
            Do: method,
            ...(hasMessage(method)
              ? {
                  merge_title_field: values['merge-title'],
                  merge_message_field: values['merge-text'],
                }
              : {}),
            // What was looked at. If somebody pushed since, nothing is merged.
            head_commit_id: merge.head.commit,
            delete_branch_after_merge: values.delete === 'on',
            force_merge: what === 'now' && Boolean(offer?.isForced),
            merge_when_checks_succeed: what === 'later',
          },
          { forget: [repoAddress(repo), '/issues'], timeout: LONG_MS },
        );
      } catch (error) {
        // Nobody knows whether it was merged before the answer was lost. The page finds out.
        await forget(repoAddress(repo));
        throw error;
      }
      setOpen(false);
      toast(what === 'later' ? t.willMerge : t.merged);
      flush();
      back();
    },
  });

  return (
    <div class="merge-form" ref={(element) => (box = element)}>
      <FormError text={at('form')} />
      <Show when={actions().length > 0 && props.offer}>
        {(offer) => (
          <Show
            when={isOpen()}
            fallback={
              <button class="button" type="button" onClick={() => open(true)}>
                <Icon name="merge" />
                {t.merge}
              </button>
            }
          >
            <form class="form" onSubmit={submit} novalidate>
              <Show when={ways().length > 1}>
                <div
                  onChange={(event) =>
                    setChosen((event.target as HTMLSelectElement).value as Method)
                  }
                >
                  <SelectField
                    name="method"
                    label={t.way}
                    value={way().method}
                    options={ways().map(({ method }) => ({
                      value: method,
                      words: METHODS[method].words,
                    }))}
                  />
                </div>
              </Show>
              <p class="muted">{METHODS[way().method].about}</p>
              <Show when={hasMessage(way().method) && way().method} keyed>
                {/* Another way has another message. What was typed for the first one goes. */}
                <TextField
                  name="merge-title"
                  label={t.commitTitle}
                  value={way().title}
                  error={at('merge-title')}
                />
                <TextArea
                  name="merge-text"
                  label={t.commitMessage}
                  value={way().message}
                  rows={5}
                />
              </Show>
              <Show when={props.data.merging.may_delete_after}>
                <label class="check">
                  <input
                    type="checkbox"
                    name="delete"
                    checked={props.data.merging.deletes_branch}
                  />
                  {t.deleteAfter({ branch: props.data.merge.head.branch })}
                </label>
              </Show>
              <Show when={offer().isForced && offer().now}>
                <p class="notice wait">
                  <Icon name="lock" />
                  <span>{t.byForceAbout}</span>
                </p>
              </Show>
              <div class="choices">
                <For each={actions()}>
                  {(what, place) => (
                    <button
                      class={['button', { quiet: place() > 0 || isAgainst(what) }]}
                      type="submit"
                      aria-busy={busy() && wants === what ? 'true' : 'false'}
                      onClick={() => (wants = what)}
                    >
                      <Show when={busy() && wants === what}>
                        <Icon name="wait" />
                      </Show>
                      {words(what)}
                    </button>
                  )}
                </For>
                <button class="button quiet" type="button" onClick={() => open(false)}>
                  {fields.cancel}
                </button>
              </div>
            </form>
          </Show>
        )}
      </Show>
    </div>
  );
}
