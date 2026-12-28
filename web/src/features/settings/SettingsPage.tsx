import { createMemo, onSettled, Show, type Component } from 'solid-js';
import { useActions } from '../../app/actions';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { ahead } from '../../design/ahead';
import { TextShape } from '../../design/Shape';
import type { Tab } from '../../design/Tabs';
import { Sections } from './parts';

/**
 * One section of some settings. The list of them is all that a new one has to go into:
 * docs/WEB.md has the steps.
 */
export interface Section {
  /** What the server calls it: `section` of its answer, and the end of its address. */
  name: string;
  /** In the list of sections. */
  words: string;
  /** The heading of its page, when `words` alone say too little. */
  title?: string;
  /** Its page, made with `sectionPage`: a chunk of its own. */
  component: Component<{ data: never }> & { preload?: () => unknown };
  /** Stands below another one and not in the list: an agent below the agents. */
  below?: string;
}

/** The type of the data belongs to the section, and `name` says which one that is. */
export const sectionPage = <T,>(component: Component<{ data: T }>) =>
  component as unknown as Section['component'];

interface Data {
  section: string;
  /** Which sections this person may see. Without it, all. */
  sections?: string[];
}

/** The page of some settings: the list of sections, and the one of the address. */
export function SettingsPage(props: {
  label: string;
  /** The address above the sections. The first one has it to itself. */
  home: string;
  sections: Section[];
}) {
  const page = usePage<Data>();
  // The list stays while a section is on its way, and nobody sees it who may not see a section.
  const known = createMemo<Data | undefined>(
    (before) => page().data ?? (page().error ? undefined : before),
  );
  const at = (data: Data) => props.sections.find((section) => section.name === data.section);
  const tabs = (data: Data): Tab[] =>
    props.sections
      .filter((s) => !s.below && (!data.sections || data.sections.includes(s.name)))
      .map((section, index) => ({
        words: section.words,
        to: index === 0 ? props.home : `${props.home}/${section.name}`,
        current: (at(data)?.below ?? data.section) === section.name,
      }));

  // The sections are small, and one goes from one to the next. Nobody should wait for their code.
  onSettled(() => {
    for (const section of props.sections) ahead(() => section.component.preload?.());
  });

  // Every section is a command of the palette, on each page of these settings.
  useActions(() => {
    const data = known();
    if (!data) return [];
    return tabs(data).map(({ words, to }) => ({ words, group: props.label, to }));
  });

  const content = () => (
    <Answered page={page()} waiting={<TextShape title={props.label} />}>
      {(data) => (
        <Show when={at(data())} keyed>
          {(section) => (
            <Page title={section.title ?? section.words}>
              <section.component data={data() as never} />
            </Page>
          )}
        </Show>
      )}
    </Answered>
  );

  return (
    <Show when={known()} fallback={content()}>
      {(data) => (
        <Sections label={props.label} sections={tabs(data())}>
          {content()}
        </Sections>
      )}
    </Show>
  );
}
