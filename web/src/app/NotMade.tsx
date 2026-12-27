import { Answered } from './Answered';
import { Page } from './Page';
import { usePage } from './use-page';
import { TextShape } from '../design/Shape';

/** Stands where a part of the interface is still missing. */
export function NotMade() {
  return (
    <p class="sheet panel" data-placeholder>
      This part of the interface is not made yet. Git and the API can do more.
    </p>
  );
}

/**
 * PLACEHOLDER for a page that somebody still has to make. It asks the server already, so what may
 * not be seen is answered as it will be. `grep -rl NotMadePage src/features` finds them all.
 */
export function NotMadePage(props: { title: string }) {
  const page = usePage<object>();
  return (
    <Answered page={page()} waiting={<TextShape title={props.title} />}>
      {() => (
        <Page title={props.title}>
          <NotMade />
        </Page>
      )}
    </Answered>
  );
}
