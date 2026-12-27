import type { JSX } from '@solidjs/web';
import { For, Match, Show, Switch } from 'solid-js';
import type { Point, Repo } from '../../api/shapes';
import type { Licence, LicenceAnswer, LicenceRule } from '../../api/shapes-source';
import { Answered } from '../../app/Answered';
import { placeAddress, pointName } from '../../app/addresses';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { CopyButton } from '../../design/CopyButton';
import { Icon, type IconName } from '../../design/Icon';
import { TextShape } from '../../design/Shape';
import './licence.css';

/** `/{owner}/{repo}/licence`: what one may do with this, in short, and the full text below. */
export default function LicencePage() {
  const page = usePage<LicenceAnswer>();
  return (
    <Answered page={page()} waiting={<TextShape title="Licence" />}>
      {(data) => (
        <Page title={data().licences.length > 1 ? 'Licences' : 'Licence'}>
          <Show when={data().files.length > 0} fallback={<None repo={data().repo} />}>
            <p class="lead prose">{inShort(data())}</p>
            <For each={data().licences}>{(licence) => <Summary licence={licence} />}</For>
            <Show when={data().licences.length > 0}>
              <p class="prose muted">
                These lists are a short form, and not legal advice. What counts is the text itself.
              </p>
            </Show>
            <Show when={data().point}>
              {(point) => (
                <For each={data().files}>
                  {(file) => <Text file={file} repo={data().repo} point={point()} />}
                </For>
              )}
            </Show>
          </Show>
        </Page>
      )}
    </Answered>
  );
}

function inShort({ licences, files, point }: LicenceAnswer): string {
  const custom = files.filter((file) => file.reading === 'custom').length;
  const where = point ? ` at ${pointName(point)}` : '';
  const parts: string[] = [];
  if (licences.length > 0) {
    const names = licences.map((licence) => licence.name);
    const last = names.pop();
    parts.push(`Found${where}: ${names.length > 0 ? `${names.join(', ')} and ${last}` : last}.`);
  }
  if (custom > 0)
    parts.push(
      custom === 1
        ? 'One file has terms of its own. Read them below.'
        : `${custom} files have terms of their own. Read them below.`,
    );
  if (parts.length === 0) parts.push(`The licence file${where} is empty.`);
  return parts.join(' ');
}

function None(props: { repo: Repo }) {
  return (
    <div class="sheet panel">
      <p class="prose">
        No licence file was found on the default branch.{' '}
        {props.repo.permission === 'read'
          ? 'Ask the owner what you may do with this.'
          : 'Add a file named LICENSE at the top of the repository to say what others may do with it.'}
      </p>
    </div>
  );
}

function Summary(props: { licence: Licence }) {
  return (
    <section class="sheet licence-sheet">
      <header>
        <Icon name="licence" />
        <h2 class="title">{props.licence.name}</h2>
        <span class="licence-marks">
          <Show when={props.licence.osi}>
            <span class="label" title="Accepted by the Open Source Initiative">
              Open source
            </span>
          </Show>
          <Show when={props.licence.fsf}>
            <span class="label" title="Accepted by the Free Software Foundation">
              Free software
            </span>
          </Show>
        </span>
      </header>
      <div class="licence-rules">
        <Rules title="You may" kind="may" icon="check" rules={props.licence.permitted} />
        <Rules title="You must" kind="must" icon="issue" rules={props.licence.required} />
        <Rules title="Not included" kind="not" icon="close" rules={props.licence.excluded} />
      </div>
      <Show when={props.licence.versions}>
        <p class="panel licence-more">{props.licence.versions}</p>
      </Show>
      <p class="panel licence-more">
        <a href={props.licence.about} rel="nofollow noopener noreferrer external">
          {props.licence.id} at SPDX
        </a>
      </p>
    </section>
  );
}

function Rules(props: {
  title: string;
  kind: 'may' | 'must' | 'not';
  icon: IconName;
  rules: LicenceRule[];
}): JSX.Element {
  return (
    <div class={['rules', props.kind]}>
      <h3>{props.title}</h3>
      <Show when={props.rules.length > 0} fallback={<p class="muted">Nothing</p>}>
        <ul>
          <For each={props.rules}>
            {(rule) => (
              <li>
                <span class="rule-mark">
                  <Icon name={props.icon} />
                </span>
                <span>
                  {rule.words}
                  <Show when={rule.detail}>
                    <span class="hint"> {rule.detail}</span>
                  </Show>
                </span>
              </li>
            )}
          </For>
        </ul>
      </Show>
    </div>
  );
}

function Text(props: { file: LicenceAnswer['files'][number]; repo: Repo; point: Point }) {
  const link = () => placeAddress(props.repo, props.point, props.file);
  return (
    <section class="sheet" aria-label={props.file.path}>
      <header>
        <Icon name="file" />
        <a class="address" href={link()}>
          {props.file.path}
        </a>
        <span class="muted licence-reading">
          <Switch>
            <Match when={props.file.reading === 'empty'}>Empty</Match>
            <Match when={props.file.reading === 'custom'}>
              {props.file.licences.length > 0
                ? `${props.file.licences.join(', ')} with other words added`
                : 'Custom licence'}
            </Match>
            <Match when={props.file.reading === 'known'}>{props.file.licences.join(', ')}</Match>
          </Switch>
        </span>
        <CopyButton text={props.file.text} label={`Copy the text of ${props.file.path}`} />
      </header>
      <Show when={props.file.text} fallback={<p class="panel">This file is empty.</p>}>
        <pre class="licence-text" tabindex="0" aria-label={`The text of ${props.file.path}`}>
          {props.file.text}
        </pre>
      </Show>
      <Show when={!props.file.complete}>
        <p class="panel licence-more">
          This is only the beginning. <a href={link()}>Open the file</a>
        </p>
      </Show>
    </section>
  );
}
