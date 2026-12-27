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

export const mayChange = (repo: Repo) => repo.permission !== 'read' && !repo.archived;

const api = (repo: Repo, rest: string) => `/api/v1/repos${repoAddress(repo)}/${rest}`;
/** The whole repository: its head counts branches, and its commits show their names. */
const after = (repo: Repo) => ({ forget: [repoAddress(repo)] });

function Buttons(props: ParentProps<{ busy: boolean; onClose: () => void }>) {
  return (
    <div class="choices">
      <SendButton busy={props.busy}>{props.children}</SendButton>
      <button class="button quiet" type="button" onClick={() => props.onClose()}>
        Cancel
      </button>
    </div>
  );
}

/** The name is wrong or taken, or there is nothing where it should begin. */
const atField =
  <F extends string>(name: F, start: F) =>
  (error: ApiError): Wrong<F> | undefined => {
    if (error.status === 409 || error.status === 422) return { at: name, text: error.message };
    if (error.status === 404)
      return { at: start, text: 'There is no branch, tag or commit of this name.' };
    return undefined;
  };

export function NewBranch(props: Props & { from?: string }) {
  const { busy, at, submit } = createForm<'name' | 'from'>({
    check: ({ name, from }) => {
      if (!name.trim()) return { at: 'name', text: 'Enter a name.' };
      if (!from.trim()) return { at: 'from', text: 'Enter a branch, a tag or a commit.' };
      return undefined;
    },
    send: async ({ name, from }) => {
      const body = { new_branch_name: name.trim(), old_ref_name: from.trim() };
      await change('POST', api(props.repo, 'branches'), body, after(props.repo));
      toast(`Created the branch ${name.trim()}`);
      props.onClose();
    },
    explain: atField('name', 'from'),
  });
  return (
    <Dialog title="New branch" onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <NameField name="name" label="Name" autocomplete="off" error={at('name')} />
        <TextField
          name="from"
          label="From"
          hint="A branch, a tag or the id of a commit."
          value={props.from ?? props.repo.default_branch}
          error={at('from')}
        />
        <Buttons busy={busy()} onClose={() => props.onClose()}>
          Create branch
        </Buttons>
      </form>
    </Dialog>
  );
}

export function RenameBranch(props: Props & { name: string }) {
  const { busy, at, submit } = createForm<'name'>({
    check: ({ name }) => {
      if (!name.trim()) return { at: 'name', text: 'Enter a name.' };
      if (name.trim() === props.name) return { at: 'name', text: 'This is its name already.' };
      return undefined;
    },
    send: async ({ name }) => {
      const address = api(props.repo, `branches/${encodeURIComponent(props.name)}`);
      await change('PATCH', address, { name: name.trim() }, after(props.repo));
      toast(`Renamed ${props.name} to ${name.trim()}`);
      props.onClose();
    },
    explain: atField('name', 'name'),
  });
  return (
    <Dialog title="Rename branch" onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <NameField
          name="name"
          label={`New name of ${props.name}`}
          autocomplete="off"
          value={props.name}
          error={at('name')}
        />
        <p class="hint">
          Clones keep the old name until their owners change it. Links to the old name stop working.
        </p>
        <Buttons busy={busy()} onClose={() => props.onClose()}>
          Rename branch
        </Buttons>
      </form>
    </Dialog>
  );
}

export function DeleteRef(
  props: Props & { kind: 'branch' | 'tag'; name: string; commit?: string },
) {
  const { busy, at, submit } = createForm<never>({
    send: async () => {
      const list = props.kind === 'branch' ? 'branches' : 'tags';
      const address = api(props.repo, `${list}/${encodeURIComponent(props.name)}`);
      await change('DELETE', address, undefined, after(props.repo));
      toast(`Deleted the ${props.kind} ${props.name}`);
      props.onClose();
    },
  });
  return (
    <Dialog title={`Delete the ${props.kind} ${props.name}?`} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <Show
          when={props.kind === 'branch'}
          fallback={
            <p>
              The tag and its message are gone for good. You can make a new one at{' '}
              {props.commit ? <code>{shortId(props.commit)}</code> : 'the same place'}.
            </p>
          }
        >
          <p>
            Its commits are kept for 30 days. Until then you can bring the branch back from the list
            of deleted branches.
          </p>
        </Show>
        <Buttons busy={busy()} onClose={() => props.onClose()}>
          Delete {props.kind}
        </Buttons>
      </form>
    </Dialog>
  );
}

export function NewTag(props: Props) {
  const { busy, at, submit } = createForm<'name' | 'target' | 'message'>({
    check: ({ name, target }) => {
      if (!name.trim()) return { at: 'name', text: 'Enter a name.' };
      if (!target.trim()) return { at: 'target', text: 'Enter a branch, a tag or a commit.' };
      return undefined;
    },
    send: async ({ name, target, message }) => {
      const body = { tag_name: name.trim(), target: target.trim(), message: message.trim() };
      await change('POST', api(props.repo, 'tags'), body, after(props.repo));
      toast(`Created the tag ${name.trim()}`);
      props.onClose();
    },
    explain: atField('name', 'target'),
  });
  return (
    <Dialog title="New tag" onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <NameField name="name" label="Name" autocomplete="off" error={at('name')} />
        <TextField
          name="target"
          label="At"
          hint="A branch, a tag or the id of a commit."
          value={props.repo.default_branch}
          error={at('target')}
        />
        <TextArea
          name="message"
          label="Message"
          hint="With one, Git also keeps who made the tag and when."
          error={at('message')}
        />
        <Buttons busy={busy()} onClose={() => props.onClose()}>
          Create tag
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
    after(repo),
  ).then(() => toast(`Brought back the branch ${name}`));
