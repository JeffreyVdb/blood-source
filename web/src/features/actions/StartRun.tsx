import { useNavigate } from '@solidjs/router';
import { createEffect, createSignal, For, Show, untrack } from 'solid-js';
import * as fields from '#texts/fields';
import * as t from '#texts/actions-start';
import { getJson, inWords, type ApiError } from '../../api/client';
import type { Repo } from '../../api/shapes';
import type { StartForm, Workflow } from '../../api/shapes-actions';
import { BASE } from '../../api/page';
import { repoAddress } from '../../app/addresses';
import { createForm } from '../../app/form';
import { Dialog } from '../../design/Dialog';
import { FormError, SelectField, SendButton, TextField } from '../../design/Field';
import { Name, shown } from '../../design/Name';
import { toast } from '../../design/toast';
import { actionsAddress, changeRuns, fileName, flowName, ours, runAddress, theirs } from './places';

const INPUT = 'input-';
/** Two words of the language of workflows. */
const BY_HAND = 'workflow_dispatch:';
const WHEN = 'on:';
/** Nobody types a branch in one stroke. */
const REST_MS = 300;

/** Asks what a workflow wants to know, and starts it. Without `path` one chooses which. */
export default function StartRun(props: { repo: Repo; path?: string; onClose: () => void }) {
  const navigate = useNavigate();
  const repo = untrack(() => props.repo);
  const [flows, setFlows] = createSignal<Workflow[]>();
  /** There are some, but somebody switched them off. */
  const [areOff, setOff] = createSignal(false);
  const [path, setPath] = createSignal(untrack(() => props.path) ?? '');
  const [ref, setRef] = createSignal(repo.default_branch);
  const [loaded, setLoaded] = createSignal<{ path: string; ref: string; form: StartForm }>();
  /** Only what the chosen workflow asks for on the chosen branch, and nothing while that loads. */
  const form = () => {
    const now = loaded();
    return now && now.path === path() && now.ref === ref() ? now.form : undefined;
  };
  const [wrong, setWrong] = createSignal<string>();
  const [branches, setBranches] = createSignal<string[]>([]);

  const load = async () => {
    try {
      const all = await getJson(`${ours(repo)}/workflows`, { read: (json) => json as Workflow[] });
      const usable = all.filter((flow) => flow.by_hand && flow.on);
      setOff(usable.length === 0 && all.some((flow) => flow.by_hand && !flow.gone));
      setFlows(usable);
      setPath((path) => path || (usable[0]?.path ?? ''));
    } catch (error) {
      setWrong(inWords(error));
    }
  };
  void load();
  void getJson(`${BASE}/repos${repoAddress(repo)}/refs?kind=branch&limit=50`, {
    read: (json) => (json as { names: string[] }).names,
  }).then(setBranches, () => undefined);

  // Another branch can ask for other things.
  createEffect(
    () => ({ path: path(), ref: ref() }),
    ({ path, ref }) => {
      if (!path) return;
      setWrong(undefined);
      const over = new AbortController();
      const timer = setTimeout(() => {
        const words = new URLSearchParams({ ref });
        const address = `${ours(repo)}/workflows/${encodeURIComponent(path)}/form?${words}`;
        getJson(address, { read: (json) => json as StartForm, signal: over.signal }).then(
          (form) => {
            setLoaded({ path, ref, form });
          },
          (error: unknown) => {
            if (over.signal.aborted) return;
            setWrong(isMissing(error) ? t.notOnBranch : inWords(error));
          },
        );
      }, REST_MS);
      return () => {
        clearTimeout(timer);
        over.abort();
      };
    },
  );

  const toWorkflows = (words: string) => (
    <a href={`${actionsAddress(repo)}/workflows`} onClick={() => props.onClose()}>
      {words}
    </a>
  );

  const { busy, at, submit } = createForm<string>({
    check: (values) => {
      if (!form()) return { at: 'form', text: wrong() ?? t.notYet };
      for (const { name, required, type } of form()?.inputs ?? [])
        if (required && type !== 'boolean' && !values[INPUT + name]?.trim())
          return { at: INPUT + name, text: t.enterValue };
      return undefined;
    },
    send: async (values) => {
      const { onClose } = untrack(() => ({ ...props }));
      const { path, ref } = untrack(loaded)!;
      const inputs: Record<string, string> = {};
      for (const { name, type } of form()?.inputs ?? []) {
        const value = values[INPUT + name];
        inputs[name] = type === 'boolean' ? String(value !== undefined) : (value ?? '');
      }
      const address = `${theirs(repo)}/workflows/${encodeURIComponent(path)}/dispatches`;
      const body = { ref, inputs, return_run_info: true };
      const read = (json: unknown) => (json as { run_number: number }).run_number;
      const number = await changeRuns(repo, 'POST', address, body, read);
      onClose();
      toast(t.started);
      navigate(runAddress(repo, number));
    },
  });

  return (
    <Dialog title={t.title} onClose={() => props.onClose()}>
      <Show
        when={flows()?.length !== 0}
        fallback={
          <p class="prose">
            <Show when={!areOff()} fallback={t.allOff({ link: toWorkflows })}>
              {t.noneByHand({ code: () => <code>{BY_HAND}</code>, on: () => <code>{WHEN}</code> })}
            </Show>
          </p>
        }
      >
        <form class="form" onSubmit={submit} novalidate>
          <FormError text={at('form') ?? wrong()} />
          <Show
            when={!props.path}
            fallback={
              <p>
                <strong>
                  <Name
                    of={flows()?.find((flow) => flow.path === path())?.name ?? fileName(path())}
                  />
                </strong>
              </p>
            }
          >
            <div
              onChange={(event) => setPath((event.target as unknown as HTMLSelectElement).value)}
            >
              <SelectField
                name="workflow"
                label={t.workflow}
                value={path()}
                options={(flows() ?? []).map((flow) => ({
                  value: flow.path,
                  words: flowName(flow.name, flow.path),
                }))}
              />
            </div>
          </Show>
          <div
            onInput={(event) => setRef((event.target as unknown as HTMLInputElement).value.trim())}
          >
            <TextField
              name="ref"
              label={t.ref}
              hint={t.refHint}
              value={repo.default_branch}
              list="start-branches"
              exact
            />
            <datalist id="start-branches">
              <For each={branches()}>{(name) => <option value={name} />}</For>
            </datalist>
          </div>
          <For each={form()?.inputs ?? []} keyed={(input) => input.name}>
            {(input) => <Input of={input()} error={at(INPUT + input().name)} />}
          </For>
          <div class="choices">
            <SendButton busy={busy()}>{t.start}</SendButton>
            <button class="button quiet" type="button" onClick={() => props.onClose()}>
              {fields.cancel}
            </button>
          </div>
        </form>
      </Show>
    </Dialog>
  );
}

const isMissing = (error: unknown) => (error as ApiError).status === 404;

/** One thing that a workflow asks for. Its name and description come from the file. */
function Input(props: { of: StartForm['inputs'][number]; error?: string }) {
  const name = () => INPUT + props.of.name;
  const label = () => shown(props.of.description || props.of.name);
  const hint = () => (props.of.required ? t.required : undefined);
  return (
    <Show
      when={props.of.type === 'boolean'}
      fallback={
        <Show
          when={props.of.type === 'choice'}
          fallback={
            <TextField
              name={name()}
              label={label()}
              hint={hint()}
              value={props.of.default}
              error={props.error}
              exact
            />
          }
        >
          <SelectField
            name={name()}
            label={label()}
            value={props.of.default || props.of.options[0]}
            error={props.error}
            options={props.of.options.map((value) => ({ value, words: shown(value) }))}
          />
        </Show>
      }
    >
      <label class="check">
        <input type="checkbox" name={name()} checked={props.of.default === 'true'} />
        <span dir="auto">{label()}</span>
      </label>
    </Show>
  );
}
