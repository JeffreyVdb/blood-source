import { createSignal, flush, For, Show } from 'solid-js';
import * as t from '#texts/branch-rules';
import { change } from '../../api/page';
import type { BranchesData, BranchRule } from '../../api/shapes-settings';
import { listInWords } from '../../app/language';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { createAct } from '../settings/act';
import { Confirm, NotOffered, Part } from '../settings/parts';
import { repoApi } from './api';
import { RuleForm } from './RuleForm';
import { canMove, moved, whoOf } from './rules';

/** The rules for branches that not everybody who may write can do everything with. */
export default function BranchesSection(props: { data: BranchesData }) {
  const { run, busy, error } = createAct();
  /** The id of the rule that is open, or 0 for a new one. */
  const [open, setOpen] = createSignal<number>();
  const [deleting, setDeleting] = createSignal<BranchRule>();
  let box!: HTMLDivElement;
  const repo = () => props.data.repo;
  const rules = () => props.data.rules;
  const names = () => rules().map(({ rule_name }) => rule_name);
  const at = () => `${repoApi(repo())}/branch_protections`;
  const show = (id: number | undefined) => {
    const before = open();
    setOpen(id);
    flush();
    // Where somebody was: at the form, and afterwards at the button that opened it.
    const next =
      id === undefined
        ? (box.querySelector<HTMLElement>(`[data-rule="${before}"]`) ??
          box.querySelector<HTMLElement>('h2'))
        : box.querySelector<HTMLElement>('.rule-form :is(h3, input:not([type="hidden"]))');
    next?.focus();
  };
  const move = (index: number, by: 1 | -1) => {
    const ids = moved(
      rules().map(({ id }) => id),
      index,
      by,
    );
    const to = `${at()}/priority`;
    void run('move', () => change('POST', to, { ids }, { forget: [''] }), t.orderSaved);
  };

  return (
    <div ref={(element) => (box = element)}>
      <Part title={t.title} about={t.about}>
        <Show when={repo().archived}>
          <NotOffered>{t.archived}</NotOffered>
        </Show>
        <FormError text={error()} />
        <Show
          when={rules().length > 0}
          fallback={
            <Show when={open() !== 0}>
              <p class="muted">{t.none}</p>
            </Show>
          }
        >
          <ul class="sheet rows things rules" aria-busy={busy('move') ? 'true' : 'false'}>
            <For each={rules()} keyed={(rule) => rule.id}>
              {(rule, index) => (
                <li>
                  <Show
                    when={open() === rule().id}
                    fallback={
                      <>
                        <div class="thing">
                          <span class="thing-name">
                            <code>{rule().rule_name}</code>
                          </span>
                          <span class="muted">{summary(rule())}</span>
                        </div>
                        <Show when={!repo().archived}>
                          <div class="thing-ends">
                            <button
                              class="button quiet"
                              type="button"
                              data-rule={rule().id}
                              aria-label={t.changeRule({ name: rule().rule_name })}
                              onClick={() => show(rule().id)}
                            >
                              {t.change}
                            </button>
                            <Menu
                              align="end"
                              class="icon-button"
                              label={t.moreFor({ name: rule().rule_name })}
                              button={<Icon name="more" />}
                            >
                              {(close) => (
                                <>
                                  <Show when={canMove(names(), index(), -1)}>
                                    <button
                                      type="button"
                                      onClick={() => {
                                        close();
                                        move(index(), -1);
                                      }}
                                    >
                                      {t.moveUp}
                                    </button>
                                  </Show>
                                  <Show when={canMove(names(), index(), 1)}>
                                    <button
                                      type="button"
                                      onClick={() => {
                                        close();
                                        move(index(), 1);
                                      }}
                                    >
                                      {t.moveDown}
                                    </button>
                                  </Show>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      close();
                                      setDeleting(rule());
                                    }}
                                  >
                                    {t.deleteIt}
                                  </button>
                                </>
                              )}
                            </Menu>
                          </div>
                        </Show>
                      </>
                    }
                  >
                    <RuleForm
                      repo={repo()}
                      rule={rule()}
                      checks={props.data.checks}
                      onClose={() => show(undefined)}
                    />
                  </Show>
                </li>
              )}
            </For>
          </ul>
        </Show>
        <Show when={rules().length > 1}>
          <p class="muted prose">{t.order}</p>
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
              <RuleForm
                repo={repo()}
                checks={props.data.checks}
                suggested={rules().length === 0 ? repo().default_branch : ''}
                onClose={() => show(undefined)}
              />
            </div>
          </Show>
        </Show>
      </Part>
      <Show when={deleting()}>
        {(rule) => (
          <Confirm
            title={t.deleteTitle({ name: rule().rule_name })}
            action={t.deleteIt}
            done={t.deleted}
            act={() =>
              change('DELETE', `${at()}/${encodeURIComponent(rule().rule_name)}`, undefined, {
                forget: [''],
              })
            }
            onClose={() => setDeleting(undefined)}
          >
            <p>{t.deleteAbout}</p>
          </Confirm>
        )}
      </Show>
    </div>
  );
}

const PUSH = {
  nobody: t.pushNobody,
  writers: t.pushWriters,
  listed: t.pushListed,
};

/** The most important of a rule, in a line. */
function summary(rule: BranchRule): string {
  const parts = [PUSH[whoOf(rule, 'push')]];
  if (rule.required_approvals > 0) parts.push(t.needsApprovals({ count: rule.required_approvals }));
  if (rule.enable_status_check)
    parts.push(
      rule.status_check_contexts.length > 0
        ? t.needsChecks({
            count: rule.status_check_contexts.length,
            names: listInWords(rule.status_check_contexts),
          })
        : t.needsAllChecks,
    );
  if (rule.protected_file_patterns) parts.push(t.guardsFiles);
  return parts.join(' ');
}
