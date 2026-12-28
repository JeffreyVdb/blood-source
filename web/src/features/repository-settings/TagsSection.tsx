import { createSignal, flush, For, Show } from 'solid-js';
import * as people from '#texts/branch-rules';
import * as fields from '#texts/fields';
import * as settings from '#texts/settings';
import * as t from '#texts/tag-rules';
import { change } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { TagRule, TagsData } from '../../api/shapes-settings';
import { listInWords } from '../../app/language';
import { FormError, NameField, SendButton } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm, NotOffered, Part } from '../settings/parts';
import { repoApi } from './api';
import { ListedField } from './ListedField';
import { isTeam, nameOfKey, teamKey } from './rules';

/** The rules for tags that not everybody who may write can touch. */
export default function TagsSection(props: { data: TagsData }) {
  /** The id of the rule that is open, or 0 for a new one. */
  const [open, setOpen] = createSignal<number>();
  const [deleting, setDeleting] = createSignal<TagRule>();
  let box!: HTMLDivElement;
  const repo = () => props.data.repo;
  const at = () => `${repoApi(repo())}/tag_protections`;
  const show = (id: number | undefined) => {
    const before = open();
    setOpen(id);
    flush();
    // Where somebody was: at the form, and afterwards at the button that opened it.
    const next =
      id === undefined
        ? (box.querySelector<HTMLElement>(`[data-rule="${before}"]`) ??
          box.querySelector<HTMLElement>('h2'))
        : box.querySelector<HTMLElement>('.rule-form input:not([type="hidden"])');
    next?.focus();
  };

  return (
    <div ref={(element) => (box = element)}>
      <Part title={t.title} about={t.about}>
        <Show when={repo().archived}>
          <NotOffered>{t.archived}</NotOffered>
        </Show>
        <Show
          when={props.data.rules.length > 0}
          fallback={
            <Show when={open() !== 0}>
              <p class="muted">{t.none}</p>
            </Show>
          }
        >
          <ul class="sheet rows things rules">
            <For each={props.data.rules} keyed={(rule) => rule.id}>
              {(rule) => (
                <li>
                  <Show
                    when={open() === rule().id}
                    fallback={
                      <>
                        <div class="thing">
                          <span class="thing-name">
                            <code>{rule().name_pattern}</code>
                          </span>
                          <span class="muted">{summary(rule())}</span>
                        </div>
                        <Show when={!repo().archived}>
                          <div class="thing-ends">
                            <button
                              class="button quiet"
                              type="button"
                              data-rule={rule().id}
                              aria-label={t.changeRule({ name: rule().name_pattern })}
                              onClick={() => show(rule().id)}
                            >
                              {t.change}
                            </button>
                            <ActButton
                              label={t.deleteRule({ name: rule().name_pattern })}
                              onClick={() => setDeleting(rule())}
                            >
                              {t.deleteIt}
                            </ActButton>
                          </div>
                        </Show>
                      </>
                    }
                  >
                    <TagForm
                      repo={repo()}
                      at={at()}
                      rule={rule()}
                      onClose={() => show(undefined)}
                    />
                  </Show>
                </li>
              )}
            </For>
          </ul>
        </Show>
        <Show when={!repo().archived}>
          <Show
            when={open() === 0}
            fallback={
              <button class="button" type="button" data-rule="0" onClick={() => show(0)}>
                <Icon name="plus" />
                {t.add}
              </button>
            }
          >
            <div class="sheet panel">
              <TagForm repo={repo()} at={at()} onClose={() => show(undefined)} />
            </div>
          </Show>
        </Show>
      </Part>
      <Show when={deleting()}>
        {(rule) => (
          <Confirm
            title={t.deleteTitle({ name: rule().name_pattern })}
            action={t.deleteIt}
            done={t.deleted}
            act={() => change('DELETE', `${at()}/${rule().id}`, undefined, { forget: [''] })}
            onClose={() => setDeleting(undefined)}
          >
            <p>{t.deleteAbout}</p>
          </Confirm>
        )}
      </Show>
    </div>
  );
}

function summary(rule: TagRule): string {
  const names = [
    ...rule.whitelist_usernames,
    ...rule.whitelist_teams.map((name) => people.team({ name })),
  ];
  return names.length > 0 ? t.onlyThese({ names: listInWords(names) }) : t.nobody;
}

function TagForm(props: { repo: Repo; at: string; rule?: TagRule; onClose: () => void }) {
  const { busy, at, submit, keep } = createSettingsForm<'tag-pattern' | 'tag-people'>({
    check: (values) =>
      values['tag-pattern'].trim() ? undefined : { at: 'tag-pattern', text: t.enterName },
    send: (values) => {
      const listed = JSON.parse(values['tag-people'] || '[]') as string[];
      const body = {
        name_pattern: values['tag-pattern'].trim(),
        whitelist_usernames: listed.filter((key) => !isTeam(key)),
        whitelist_teams: listed.filter(isTeam).map(nameOfKey),
      };
      return props.rule
        ? change('PATCH', `${props.at}/${props.rule.id}`, body, { forget: [''] })
        : change('POST', props.at, body, { forget: [''] });
    },
    explain: (error) =>
      error.code === 'rule-exists' || error.code === 'bad-tag-pattern'
        ? { at: 'tag-pattern', text: error.message }
        : undefined,
    saved: t.saved,
    leaves: () => props.onClose(),
  });
  return (
    <form class="form rule-form" ref={keep} onSubmit={submit} novalidate>
      <h3>
        {props.rule
          ? t.ruleFor({ name: () => <code>{props.rule?.name_pattern}</code> })
          : t.newRule}
      </h3>
      <FormError text={at('form')} />
      <NameField
        name="tag-pattern"
        label={t.name}
        hint={t.nameHint}
        value={props.rule?.name_pattern}
        error={at('tag-pattern')}
        autocomplete="off"
      />
      <fieldset class="rule-group">
        <legend>{t.who}</legend>
        <p class="hint">{t.whoHint}</p>
        <ListedField
          repo={props.repo}
          name="tag-people"
          label={t.who}
          listed={
            props.rule
              ? [...props.rule.whitelist_usernames, ...props.rule.whitelist_teams.map(teamKey)]
              : []
          }
          error={at('tag-people')}
        />
      </fieldset>
      <div class="choices">
        <SendButton busy={busy()}>{props.rule ? settings.save : t.add}</SendButton>
        <button class="button quiet" type="button" onClick={() => props.onClose()}>
          {fields.cancel}
        </button>
      </div>
    </form>
  );
}
