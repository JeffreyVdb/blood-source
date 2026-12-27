import { createMemo, For, Show } from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/licences';
import { ApiError } from '../../api/client';
import { Page } from '../../app/Page';
import { Icon } from '../../design/Icon';
import { readNotices, type Notice } from './notices';
import './licences.css';

/** scripts/pack-web puts THIRD-PARTY-NOTICES.md there. */
const FILE = '/licences.txt';
/** What one types, and so the same in every language. */
const COMMAND = 'blood-source licences';

/** `/licences`: whose work is in Blood Source. It asks for the file only here. */
export default function LicencesPage() {
  const notices = createMemo(load);
  return (
    <Page title={common.openSourceLicences}>
      <p class="lead prose">{t.lead}</p>
      <p class="prose muted">
        {t.elsewhere({
          link: () => (
            <a href={FILE} rel="external">
              {t.asFile}
            </a>
          ),
          command: () => <code>{COMMAND}</code>,
        })}
      </p>
      <div class="sheet notices">
        <For each={notices()}>{(notice) => <One notice={notice} />}</For>
      </div>
    </Page>
  );
}

function One(props: { notice: Notice }) {
  return (
    <details>
      <summary>
        <strong>{props.notice.name}</strong>
        <span class="label">{props.notice.licence}</span>
        <Icon name="down" />
      </summary>
      <For each={props.notice.parts}>
        {(part) => (
          <Show when={part.full} fallback={<p class="prose">{part.text}</p>}>
            <pre tabindex="0" aria-label={t.textOf({ name: props.notice.name })}>
              {part.text}
            </pre>
          </Show>
        )}
      </For>
    </details>
  );
}

async function load(): Promise<Notice[]> {
  let answer: Response;
  try {
    answer = await fetch(FILE);
    if (answer.ok) return readNotices(await answer.text());
  } catch (cause) {
    throw new ApiError('unreachable', common.noResponse, 0, { code: 'unreachable', cause });
  }
  throw new ApiError('status', answer.statusText, answer.status);
}
