import { Repeat } from 'solid-js';
import * as t from '#texts/common';
import { Page } from '../app/Page';

/** Page after page of the same length looks odd. These are the lengths of the lines, in turn. */
const LENGTHS = ['long', 'short', 'middle', 'long', 'middle'];

export function Lines(props: { count: number; class?: string }) {
  return (
    <div class={['shape', props.class]} aria-hidden="true">
      <Repeat count={props.count}>{(at) => <span class={LENGTHS[at % LENGTHS.length]} />}</Repeat>
    </div>
  );
}

/** The shape of a page with a list or table, for when it takes longer than a second. */
export function RowsShape(props: { title?: string; rows?: number }) {
  return (
    <Page title={props.title ?? t.loading}>
      <Lines class="sheet shape-rows" count={props.rows ?? 10} />
    </Page>
  );
}

/** The shape of a page with code. */
export function CodeShape(props: { title?: string }) {
  return (
    <Page title={props.title ?? t.loading}>
      <Lines class="sheet shape-code" count={24} />
    </Page>
  );
}

/** The shape of a page with text or a form. */
export function TextShape(props: { title?: string }) {
  return (
    <Page title={props.title ?? t.loading}>
      <Lines class="shape-text" count={6} />
    </Page>
  );
}
