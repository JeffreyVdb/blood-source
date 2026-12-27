import type { ParentProps } from 'solid-js';
import { Heading, Page } from '../../app/Page';
import './sign-in.css';

/** The front of the server, as on the poster: the words on Scarlet, what to do on a pale sheet. */
export function Front(props: ParentProps<{ title: string; say: string }>) {
  return (
    <Page title={props.title} heading="own">
      <div class="front on-scarlet">
        <div class="front-words">
          <Heading class="headline">{props.title}</Heading>
          <p class="lead">{props.say}</p>
        </div>
        <div class="front-sheet sheet on-serum">{props.children}</div>
      </div>
    </Page>
  );
}
