import type { JSX } from '@solidjs/web';
import * as repository from '#texts/repository';
import * as t from '#texts/licence';
import { For, Match, Show, Switch } from 'solid-js';
import type { Point, Repo } from '../../api/shapes';
import type { Licence, LicenceAnswer } from '../../api/shapes-source';
import { Answered } from '../../app/Answered';
import { placeAddress, pointName } from '../../app/addresses';
import { list, listInWords } from '../../app/language';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { CopyButton } from '../../design/CopyButton';
import { Icon, type IconName } from '../../design/Icon';
import { TextShape } from '../../design/Shape';
import { ruleOf, VERSIONS } from './rules';
import './licence.css';

/** `/{owner}/{repo}/licence`: what one may do with this, in short, and the full text below. */
export default function LicencePage() {
  const page = usePage<LicenceAnswer>();
  return (
    <Answered page={page()} waiting={<TextShape title={t.title} />}>
      {(data) => (
        <Page title={data().licences.length > 1 ? t.titleOfSeveral : t.title}>
          <Show
            when={data().files.length > 0 ? data().point : null}
            fallback={<None repo={data().repo} />}
          >
            {(point) => (
              <>
                <p class="lead prose">{inShort(data(), point())}</p>
                <For each={data().licences}>{(licence) => <Summary licence={licence} />}</For>
                <Show when={data().licences.length > 0}>
                  <p class="prose muted">{t.noAdvice}</p>
                </Show>
                <For each={data().files}>
                  {(file) => <Text file={file} repo={data().repo} point={point()} />}
                </For>
              </>
            )}
          </Show>
        </Page>
      )}
    </Answered>
  );
}

/** Each of them is a sentence. */
function inShort({ licences, files }: LicenceAnswer, at: Point): string {
  const point = pointName(at);
  const custom = files.filter((file) => file.reading === 'custom').length;
  const all: string[] = [];
  if (licences.length > 0)
    all.push(t.found({ point, names: listInWords(licences.map((licence) => licence.name)) }));
  if (custom > 0) all.push(t.customFiles({ count: custom }));
  return all.length > 0 ? all.join(' ') : t.onlyEmpty({ point });
}

function None(props: { repo: Repo }) {
  return (
    <div class="sheet panel">
      <p class="prose">{props.repo.permission === 'read' ? t.noneToReader : t.noneToWriter}</p>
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
            <span class="label" title={t.openSourceWhy}>
              {t.openSource}
            </span>
          </Show>
          <Show when={props.licence.fsf}>
            <span class="label" title={t.freeSoftwareWhy}>
              {t.freeSoftware}
            </span>
          </Show>
        </span>
      </header>
      <div class="licence-rules">
        <Rules title={t.permitted} kind="may" icon="check" codes={props.licence.permitted} />
        <Rules title={t.required} kind="must" icon="issue" codes={props.licence.required} />
        <Rules title={t.excluded} kind="not" icon="close" codes={props.licence.excluded} />
      </div>
      <Show when={VERSIONS[props.licence.versions]}>
        <p class="panel licence-more">{VERSIONS[props.licence.versions]}</p>
      </Show>
      <p class="panel licence-more">
        <a href={props.licence.about} rel="nofollow noopener noreferrer external">
          {t.atSpdx({ id: props.licence.id })}
        </a>
      </p>
    </section>
  );
}

function Rules(props: {
  title: string;
  kind: 'may' | 'must' | 'not';
  icon: IconName;
  codes: string[];
}): JSX.Element {
  const rules = () => props.codes.map((code) => ruleOf(props.kind, code));
  return (
    <div class={['rules', props.kind]}>
      <h3>{props.title}</h3>
      <Show when={rules().length > 0} fallback={<p class="muted">{t.nothing}</p>}>
        <ul>
          <For each={rules()}>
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
            <Match when={props.file.reading === 'empty'}>{t.isEmpty}</Match>
            <Match when={props.file.reading === 'custom'}>
              {props.file.licences.length > 0
                ? t.withMore({ names: list(props.file.licences) })
                : repository.customLicence}
            </Match>
            <Match when={props.file.reading === 'known'}>{list(props.file.licences)}</Match>
          </Switch>
        </span>
        <CopyButton text={props.file.text} label={t.copyText({ path: props.file.path })} />
      </header>
      <Show when={props.file.text} fallback={<p class="panel">{t.fileIsEmpty}</p>}>
        <pre class="licence-text" tabindex="0" aria-label={t.textOf({ path: props.file.path })}>
          {props.file.text}
        </pre>
      </Show>
      <Show when={!props.file.complete}>
        <p class="panel licence-more">
          {t.isCut({ link: (words) => <a href={link()}>{words}</a> })}
        </p>
      </Show>
    </section>
  );
}
