import { useNavigate } from '@solidjs/router';
import { createSignal, createUniqueId, For, onSettled, Show, untrack } from 'solid-js';
import * as d from '#texts/discussion';
import * as settings from '#texts/settings';
import * as t from '#texts/releases';
import { ApiError, getJson } from '../../api/client';
import { BASE, change, fetchPage } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { TagsData } from '../../api/shapes-history';
import type { WriteReleaseData } from '../../api/shapes-releases';
import { repoAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { createForm } from '../../app/form';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { FormError, TextArea, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { TextShape } from '../../design/Shape';
import { toast } from '../../design/toast';
import { ours } from '../discussion/api';
import { Conflict } from '../discussion/Conflict';
import { createDraft } from '../discussion/draft-form';
import { DraftNote } from '../discussion/DraftNote';
import { MarkdownEditor, type Writing } from '../discussion/MarkdownEditor';
import { Confirm } from '../settings/parts';
import { editAddress, releaseAddress, releasesAddress } from './addresses';
import { AssetsPart } from './AssetsPart';
import './releases.css';

/** `/{owner}/{repo}/releases/new`, also with `?tag=`, and `/releases/edit/{tag}`. */
export default function WriteReleasePage() {
  const page = usePage<WriteReleaseData>();
  const titleOf = (data: WriteReleaseData) =>
    data.release.id === 0 ? t.create : t.editTitle({ tag: data.release.tag });
  return (
    <Answered page={page()} waiting={<TextShape title={t.title} />}>
      {(data) => (
        <Page title={titleOf(data())}>
          <Show when={!data().repo.archived} fallback={<p class="lead prose">{t.archived}</p>}>
            {/* Another release is another form, and so is a draft that was published. */}
            <Show when={`${data().repo.id}/${data().release.id}/${data().release.draft}`} keyed>
              <Write data={data()} />
            </Show>
          </Show>
        </Page>
      )}
    </Answered>
  );
}

type Field = 'tag' | 'target' | 'tag-message' | 'title' | 'body' | 'prerelease' | 'archives';
/** What a button of the form does with the release. */
type Way = 'publish' | 'draft' | 'save';

function Write(props: { data: WriteReleaseData }) {
  const navigate = useNavigate();
  const { repo, release } = untrack(() => props.data);
  const isNew = release.id === 0;
  /** A published one keeps its tag. */
  const isPublished = !release.draft;
  let writing!: Writing;
  let way: Way = 'publish';
  /** What the server had when the writing began, or when somebody saw that it had changed. */
  let base = { body: release.body, version: release.version };
  const [conflict, setConflict] = createSignal<{ saved: string; mine: string }>();
  const [doing, setDoing] = createSignal<Way>();
  const [isDeleting, setDeleting] = createSignal(false);
  const draft = createDraft({
    place: () => `${repo.id}/releases/${release.id || 'new'}`,
    version: () => base.version,
    onRestore: ({ version }) => {
      if (version !== undefined && version !== base.version) base = { body: '\0', version };
    },
  });
  const tags = useTags(untrack(() => props.data));

  const send = async (values: Record<Field, string>): Promise<void> => {
    const body = {
      ...(isPublished
        ? {}
        : {
            tag: values.tag.trim(),
            target: values.target?.trim() ?? release.target,
            tag_message: values['tag-message']?.trim() ?? release.tag_message,
          }),
      title: values.title.trim(),
      body: values.body ?? '',
      prerelease: values.prerelease === 'on',
      hide_archives: values.archives !== 'on',
      draft: way === 'draft',
      ...(isNew ? {} : { version: base.version }),
    };
    let tag: string;
    try {
      tag = await change(
        isNew ? 'POST' : 'PATCH',
        `${ours(repo)}/releases${isNew ? '' : `/${release.id}`}`,
        body,
        {
          forget: [repoAddress(repo)],
          read: (json) => (json as { tag_name: string }).tag_name,
        },
      );
    } catch (error) {
      if (!(error instanceof ApiError) || error.code !== 'outdated' || isNew) throw error;
      const now = await getSaved(repo, release.tag);
      const mine = values.body ?? '';
      const isSame = now.body === base.body || now.body === mine;
      base = now;
      if (isSame) return send(values);
      setConflict({ saved: now.body, mine });
      return;
    }
    draft.sent();
    if (way !== 'draft') return navigate(releaseAddress(repo, tag));
    toast(isPublished ? t.withdrawn : t.draftSaved);
    navigate(editAddress(repo, tag), { replace: !isNew });
    if (!isNew) base = await getSaved(repo, tag);
  };
  const { busy, at, submit } = createForm<Field>({
    check: ({ tag }) => (isPublished || tag?.trim() ? undefined : { at: 'tag', text: t.enterTag }),
    send: async (values) => {
      setDoing(way);
      try {
        await send(values);
      } finally {
        setDoing(undefined);
      }
    },
    explain: (error) => {
      const { code, message: text, status } = error;
      if (!isPublished && TAG_CODES.has(code ?? '')) return { at: 'tag', text };
      if (!isPublished && status === 404) return { at: 'target', text: t.noSuchTarget };
      if (code !== 'text-too-long') return undefined;
      return { at: error.values.what === 'title' ? 'title' : 'body', text };
    },
  });
  const remove = async () => {
    await change('DELETE', `/api/v1/repos${repoAddress(repo)}/releases/${release.id}`, undefined, {
      forget: [],
    });
    draft.sent();
    navigate(releasesAddress(repo), { replace: true });
  };
  const press = (to: Way) => () => (way = to);
  const isDoing = (which: Way) => busy() && doing() === which;

  return (
    <div class="write-release">
      <form
        class="writing-form"
        ref={draft.keep}
        // Whoever sends it with Ctrl+Enter gets what the first button does.
        onSubmit={(event) => {
          if (!event.submitter) way = isPublished ? 'save' : 'publish';
          return submit(event);
        }}
        novalidate
      >
        <DraftNote draft={draft} />
        <FormError text={at('form')} />
        <Show when={conflict()}>
          {(both) => (
            <Conflict
              saved={both().saved}
              mine={both().mine}
              onTake={() => {
                writing.set(both().saved);
                setConflict(undefined);
                writing.focus();
              }}
            />
          )}
        </Show>
        <Show when={!isPublished}>
          <div class="release-tag-fields" onInput={tags.typed}>
            <TextField
              name="tag"
              label={t.tag}
              hint={tags.hint()}
              list={tags.list}
              placeholder="v1.0.0"
              exact
              value={release.tag}
              error={at('tag')}
            />
            <datalist id={tags.list}>
              <For each={tags.free()}>{(name) => <option value={name} />}</For>
            </datalist>
            <Show when={tags.isNew()}>
              <TextField
                name="target"
                label={t.target}
                hint={t.targetHint}
                exact
                value={release.target || repo.default_branch}
                error={at('target')}
              />
              <TextArea
                name="tag-message"
                label={t.tagMessage}
                hint={t.tagMessageHint}
                rows={2}
                value={release.tag_message}
                error={at('tag-message')}
              />
            </Show>
          </div>
        </Show>
        <TextField
          name="title"
          label={t.name}
          hint={t.nameHint}
          value={release.title}
          error={at('title')}
        />
        <MarkdownEditor
          repo={repo}
          name="body"
          label={t.notes}
          value={release.body}
          placeholder={t.notesPlaceholder}
          busy={busy()}
          error={at('body')}
          ref={(it) => (writing = it)}
        />
        <label class="choice">
          <input type="checkbox" name="prerelease" checked={release.prerelease} />
          <span>
            <strong>{t.prerelease}</strong>
            <span class="hint">{t.prereleaseHint}</span>
          </span>
        </label>
        <label class="choice">
          <input type="checkbox" name="archives" checked={!release.hide_archives} />
          <span>
            <strong>{t.archives}</strong>
            <span class="hint">{t.archivesHint}</span>
          </span>
        </label>
        <div class="writing-end">
          <Way
            busy={isDoing(isPublished ? 'save' : 'publish')}
            onClick={press(isPublished ? 'save' : 'publish')}
          >
            {conflict() ? d.saveMine : isPublished ? settings.save : t.publish}
          </Way>
          <Way busy={isDoing('draft')} quiet onClick={press('draft')}>
            {isPublished ? t.withdraw : t.saveDraft}
          </Way>
          <Show when={!isNew}>
            <button class="button quiet" type="button" onClick={() => setDeleting(true)}>
              <Icon name="bin" />
              {t.remove}
            </button>
          </Show>
        </div>
      </form>
      <Show
        when={!isNew}
        fallback={
          <section class="release-assets">
            <h2 class="title">{t.files}</h2>
            <p class="prose muted">{t.filesLater}</p>
          </section>
        }
      >
        <AssetsPart data={props.data} />
      </Show>
      <Show when={isDeleting()}>
        <Confirm
          title={t.askDelete({ name: release.title || release.tag })}
          action={t.deleteIt}
          done={t.deleted({ name: release.title || release.tag })}
          act={remove}
          onClose={() => setDeleting(false)}
        >
          <p>{t.deleteAbout}</p>
          <Show when={isPublished}>
            <p>{t.tagStays({ tag: () => <bdi>{release.tag}</bdi> })}</p>
          </Show>
        </Confirm>
      </Show>
    </div>
  );
}

const TAG_CODES = new Set(['release-exists', 'tag-exists', 'tag-in-the-way', 'bad-tag-name']);

function Way(props: { busy: boolean; quiet?: boolean; onClick: () => void; children: string }) {
  return (
    <button
      class={['button', { quiet: props.quiet }]}
      type="submit"
      aria-busy={props.busy ? 'true' : 'false'}
      onClick={() => props.onClick()}
    >
      <Show when={props.busy}>
        <Icon name="wait" />
      </Show>
      {props.children}
    </button>
  );
}

/** What the server has now, however fresh the page is. */
const getSaved = (repo: Repo, tag: string) =>
  getJson(`${BASE}/page${editAddress(repo, tag)}`, {
    read: (json) => {
      const { body, version } = (json as WriteReleaseData).release;
      return { body, version };
    },
  });

const TYPING_MS = 250;

/**
 * Whether the tag that somebody types is there. If it is not, publishing makes it, and the form asks
 * where. The list of tags is also what the field suggests.
 */
function useTags({ repo, release }: WriteReleaseData) {
  const [state, setState] = createSignal<'there' | 'new' | undefined>(
    release.id === 0 ? undefined : release.tag_state === 'to-make' ? 'new' : 'there',
  );
  const [free, setFree] = createSignal<string[]>([]);
  let timer: ReturnType<typeof setTimeout> | undefined;
  let last = '';
  const look = async (typed: string) => {
    last = typed;
    const query = typed && `?${new URLSearchParams({ q: typed })}`;
    const { data } = await fetchPage<TagsData>(`${repoAddress(repo)}/tags${query}`);
    // An empty repository has no such page, and an answer about what was there before is too late.
    if (!data?.items || last !== typed) return;
    setFree(data.items.filter((tag) => !tag.release).map(({ name }) => name));
    const isThere = data.items.some(({ name }) => name === typed);
    // With so many that fit, it can be one that is not in the answer. The server decides.
    const isSure = isThere || data.total <= data.items.length;
    setState(!typed || !isSure ? undefined : isThere ? 'there' : 'new');
  };
  onSettled(() => {
    if (release.draft)
      void look(document.querySelector<HTMLInputElement>('#tag')?.value.trim() ?? '');
    return () => clearTimeout(timer);
  });
  return {
    list: createUniqueId(),
    free,
    isNew: () => state() === 'new',
    hint: () => (state() === 'there' ? t.tagIsThere : state() === 'new' ? t.tagIsNew : t.tagHint),
    typed: (event: InputEvent) => {
      const field = event.target as HTMLInputElement;
      if (field.name !== 'tag') return;
      clearTimeout(timer);
      timer = setTimeout(() => void look(field.value.trim()), TYPING_MS);
    },
  };
}
