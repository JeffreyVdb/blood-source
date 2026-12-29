import { useLocation, useNavigate } from '@solidjs/router';
import { createSignal, onSettled, Show, untrack } from 'solid-js';
import * as fields from '#texts/fields';
import * as discussion from '#texts/discussion';
import * as t from '#texts/wiki';
import { ApiError } from '../../api/client';
import type { WikiData } from '../../api/shapes-wiki';
import { repoAddress } from '../../app/addresses';
import { createForm } from '../../app/form';
import { Page } from '../../app/Page';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Conflict } from '../discussion/Conflict';
import { createDraft } from '../discussion/draft-form';
import { DraftNote } from '../discussion/DraftNote';
import { MarkdownEditor, type Writing } from '../discussion/MarkdownEditor';
import { changePage, createPage, getPage, HOME, renderPage, wikiAddress } from './api';

/** Writes a new page or changes one. */
export default function WritePage(props: { data: WikiData }) {
  const title = () => {
    const { view, shown } = props.data;
    return view === 'edit' && shown ? t.editTitle({ title: shown.title }) : t.newPage;
  };
  const isTooMuch = () => props.data.shown !== undefined && props.data.text === undefined;
  return (
    <Page title={title()}>
      <Show when={!isTooMuch()} fallback={<p class="lead prose">{t.notHere}</p>}>
        {/* Another page is another form. An answer that is only newer leaves what somebody typed. */}
        <Show when={props.data.shown?.link ?? `new ${props.data.name}`} keyed>
          {(key) => <Form data={props.data} key={key} />}
        </Show>
      </Show>
    </Page>
  );
}

const ABOUT_TITLE = ['page-exists', 'bad-page-title', 'long-page-title', 'reserved-page-title'];

function Form(props: { data: WikiData; key: string }) {
  const location = useLocation();
  const navigate = useNavigate();
  const { repo, shown, text, total } = untrack(() => props.data);
  const isNamed = /\/wiki\/(?!_new$)./.test(untrack(() => location.pathname));
  const name = shown?.title ?? (isNamed ? untrack(() => props.data.name) : total === 0 ? HOME : '');
  let writing!: Writing;
  let form!: HTMLFormElement;
  /** What the server had when the writing began, or when somebody saw that it had changed. */
  let base = { text: text ?? '', sha: shown?.sha ?? '' };
  const [conflict, setConflict] = createSignal<{ saved: string; mine: string }>();
  /** Somebody deleted the page, or gave it another title, while this one was writing. */
  const [isGone, setGone] = createSignal(false);
  const draft = createDraft({
    place: () => `${repoAddress(repo)}/wiki/${shown?.link ?? ''}`,
    more: () => ({ sha: [base.sha] }),
    onRestore: ({ fields }) => {
      const sha = fields.sha?.[0] ?? '';
      // It began with an older text, which is not known any more. The server will say so.
      if (sha !== base.sha) base = { text: sha === shown?.sha ? (text ?? '') : '\0', sha };
    },
  });
  onSettled(() => {
    if (name) writing.focus();
    else (form.elements.namedItem('title') as HTMLElement).focus();
  });

  const send = async (words: { title: string; text: string; message: string }): Promise<void> => {
    const isNew = !shown || untrack(isGone);
    try {
      const saved = isNew
        ? await createPage(repo, words)
        : await changePage(repo, shown.link, base.sha, words);
      draft.sent();
      navigate(wikiAddress(repo, saved.sub_url));
    } catch (error) {
      if (!(error instanceof ApiError) || isNew) throw error;
      if (error.code !== 'outdated' && error.code !== 'no-such-page') throw error;
      const now = await getPage(repo, shown.link);
      if (!now) {
        setGone(true);
        setConflict(undefined);
        return;
      }
      const isSame = now.text === base.text || now.text === words.text;
      base = { text: now.text, sha: now.sha };
      draft.changed();
      // Somebody had the same idea.
      if (isSame) return send(words);
      setConflict({ saved: now.text, mine: words.text });
    }
  };
  const { busy, at, submit } = createForm<'title' | 'text' | 'message'>({
    check: ({ title }) => (title.trim() ? undefined : { at: 'title', text: t.enterTitle }),
    send: ({ title, text, message }) =>
      // A form has two characters at the end of each line. The files of a wiki have one.
      send({ title: title.trim(), text: text.replace(/\r\n/g, '\n'), message: message.trim() }),
    explain: (error) => {
      if (ABOUT_TITLE.includes(error.code ?? '')) return { at: 'title', text: error.message };
      if (error.code === 'page-too-large') return { at: 'text', text: error.message };
      return undefined;
    },
  });
  return (
    <form
      class="writing-form wiki-form"
      ref={(element) => {
        form = element;
        draft.keep(element);
      }}
      onSubmit={submit}
      novalidate
    >
      <DraftNote draft={draft} />
      <FormError text={at('form')} />
      <div role="alert">
        <Show when={isGone()}>
          <p class="notice wait">
            <Icon name="wait" />
            <span>{t.goneMeanwhile}</span>
          </p>
        </Show>
      </div>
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
      <TextField name="title" label={t.pageTitle} value={name} error={at('title')} />
      <MarkdownEditor
        repo={repo}
        name="text"
        label={t.text}
        value={text}
        hint={t.textHint({ example: (words) => <code>{words}</code> })}
        busy={busy()}
        error={at('text')}
        noFiles
        noMentions
        render={(text) => renderPage(repo, text)}
        ref={(it) => (writing = it)}
      />
      <TextField name="message" label={t.message} hint={t.messageHint} error={at('message')} />
      <div class="writing-end">
        <SendButton busy={busy()}>
          {isGone() ? t.saveAsNew : conflict() ? discussion.saveMine : t.save}
        </SendButton>
        {/* What was typed stays in this browser, and is there again. */}
        <a class="button quiet" href={wikiAddress(repo, shown?.link)}>
          {fields.cancel}
        </a>
      </div>
    </form>
  );
}
