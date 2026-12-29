import * as t from '#texts/branches';
import * as fields from '#texts/fields';
import * as tags from '#texts/tags';
import { Show, type ParentProps } from 'solid-js';
import type { ApiError } from '../../api/client';
import { change } from '../../api/page';
import type { Repo } from '../../api/shapes';
import { repoAddress, shortId } from '../../app/addresses';
import { createForm, type Wrong } from '../../app/form';
import { Dialog } from '../../design/Dialog';
import { FormError, NameField, SendButton, TextArea, TextField } from '../../design/Field';
import { toast } from '../../design/toast';

/** What one can do with branches and tags. All of it goes through the API that scripts use too. */
interface Props {
  repo: Repo;
  onClose: () => void;
}

/** Nobody changes those of a mirror: they come from the other server. */
export const mayChange = (repo: Repo) =>
  repo.permission !== 'read' && !repo.archived && !repo.mirror;

const api = (repo: Repo, rest: string) => `/api/v1/repos${repoAddress(repo)}/${rest}`;
/** The head of the repository counts branches, commits show their names, and lists the last push. */
const after = { forget: [''] };

function Buttons(props: ParentProps<{ busy: boolean; onClose: () => void }>) {
  return (
    <div class="choices">
      <SendButton busy={props.busy}>{props.children}</SendButton>
      <button class="button quiet" type="button" onClick={() => props.onClose()}>
        {fields.cancel}
      </button>
    </div>
  );
}

/** The name is wrong or taken, or there is nothing where it should begin. */
const atField =
  <F extends string>(name: F, start: F) =>
  (error: ApiError): Wrong<F> | undefined => {
    if (error.status === 409 || error.status === 422) return { at: name, text: error.message };
    if (error.status === 404) return { at: start, text: t.noSuchRef };
    return undefined;
  };

export function NewBranch(props: Props & { from?: string }) {
  const { busy, at, submit } = createForm<'name' | 'from'>({
    check: ({ name, from }) => {
      if (!name.trim()) return { at: 'name', text: fields.enterName };
      if (!from.trim()) return { at: 'from', text: t.enterRef };
      return undefined;
    },
    send: async ({ name, from }) => {
      const body = { new_branch_name: name.trim(), old_ref_name: from.trim() };
      await change('POST', api(props.repo, 'branches'), body, after);
      toast(t.created({ branch: name.trim() }));
      props.onClose();
    },
    explain: atField('name', 'from'),
  });
  return (
    <Dialog title={t.create} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <NameField name="name" label={fields.name} autocomplete="off" error={at('name')} />
        <TextField
          name="from"
          label={t.from}
          hint={t.refHint}
          value={props.from ?? props.repo.default_branch}
          error={at('from')}
        />
        <Buttons busy={busy()} onClose={() => props.onClose()}>
          {t.createIt}
        </Buttons>
      </form>
    </Dialog>
  );
}

export function RenameBranch(props: Props & { name: string }) {
  const { busy, at, submit } = createForm<'name'>({
    check: ({ name }) => {
      if (!name.trim()) return { at: 'name', text: fields.enterName };
      if (name.trim() === props.name) return { at: 'name', text: t.sameName };
      return undefined;
    },
    send: async ({ name }) => {
      const address = api(props.repo, `branches/${encodeURIComponent(props.name)}`);
      await change('PATCH', address, { name: name.trim() }, after);
      toast(t.renamed({ from: props.name, to: name.trim() }));
      props.onClose();
    },
    explain: atField('name', 'name'),
  });
  return (
    <Dialog title={t.renameIt} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <NameField
          name="name"
          label={t.newName({ branch: props.name })}
          autocomplete="off"
          value={props.name}
          error={at('name')}
        />
        <p class="hint">{t.renameHint}</p>
        <Buttons busy={busy()} onClose={() => props.onClose()}>
          {t.renameIt}
        </Buttons>
      </form>
    </Dialog>
  );
}

export function DeleteRef(
  props: Props & { kind: 'branch' | 'tag'; name: string; commit?: string },
) {
  const isBranch = () => props.kind === 'branch';
  const { busy, at, submit } = createForm<never>({
    send: async () => {
      const list = isBranch() ? 'branches' : 'tags';
      const address = api(props.repo, `${list}/${encodeURIComponent(props.name)}`);
      await change('DELETE', address, undefined, after);
      toast(
        isBranch() ? t.deletedBranch({ branch: props.name }) : tags.deleted({ tag: props.name }),
      );
      props.onClose();
    },
  });
  return (
    <Dialog
      title={isBranch() ? t.askDelete({ branch: props.name }) : tags.askDelete({ tag: props.name })}
      onClose={() => props.onClose()}
    >
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <Show
          when={isBranch()}
          fallback={
            <p>
              <Show when={props.commit} fallback={tags.goneFromPlace}>
                {(commit) => tags.gone({ commit: () => <code>{shortId(commit())}</code> })}
              </Show>
            </p>
          }
        >
          <p>{t.kept}</p>
        </Show>
        <Buttons busy={busy()} onClose={() => props.onClose()}>
          {isBranch() ? t.deleteBranch : tags.deleteTag}
        </Buttons>
      </form>
    </Dialog>
  );
}

export function NewTag(props: Props) {
  const { busy, at, submit } = createForm<'name' | 'target' | 'message'>({
    check: ({ name, target }) => {
      if (!name.trim()) return { at: 'name', text: fields.enterName };
      if (!target.trim()) return { at: 'target', text: t.enterRef };
      return undefined;
    },
    send: async ({ name, target, message }) => {
      const body = { tag_name: name.trim(), target: target.trim(), message: message.trim() };
      await change('POST', api(props.repo, 'tags'), body, after);
      toast(tags.created({ tag: name.trim() }));
      props.onClose();
    },
    explain: atField('name', 'target'),
  });
  return (
    <Dialog title={tags.create} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <NameField name="name" label={fields.name} autocomplete="off" error={at('name')} />
        <TextField
          name="target"
          label={tags.at}
          hint={t.refHint}
          value={props.repo.default_branch}
          error={at('target')}
        />
        <TextArea
          name="message"
          label={tags.message}
          hint={tags.messageHint}
          error={at('message')}
        />
        <Buttons busy={busy()} onClose={() => props.onClose()}>
          {tags.createIt}
        </Buttons>
      </form>
    </Dialog>
  );
}

/** Makes a deleted branch again, at the commit that it had. */
export const bringBack = (repo: Repo, name: string, commit: string) =>
  change(
    'POST',
    api(repo, 'branches'),
    { new_branch_name: name, old_ref_name: commit },
    after,
  ).then(() => toast(t.broughtBack({ branch: name })));
