import { Show } from 'solid-js';
import type { FrontData } from '../../api/shapes-people';
import { Heading, Page } from '../../app/Page';
import { counted } from '../../app/query';
import { RepositoryRows } from '../explore/Repositories';

/** What a stranger finds: whose server this is, the way in, and what is public. */
export default function Front(props: { data: FrontData }) {
  return (
    <Page title={props.data.host} heading="own">
      <section class="front on-scarlet">
        <div class="front-words">
          <Heading class="headline address">{props.data.host}</Heading>
          <p class="lead">Git repositories, kept on this server and served by Blood Source.</p>
          <div class="choices">
            <a class="button large" href="/user/login">
              Sign in
            </a>
            <a class="button large quiet" href="/explore/repos">
              Explore
            </a>
          </div>
        </div>
      </section>
      <section class="front-list stack">
        <h2 class="title">Public repositories</h2>
        <Show
          when={props.data.repositories.length > 0}
          fallback={<p>There are none. Sign in to see those that you have a part in.</p>}
        >
          <RepositoryRows items={props.data.repositories} />
          <Show when={props.data.total > props.data.repositories.length}>
            <p>
              <a href="/explore/repos">
                All {counted(props.data.total, 'public repository', 'public repositories')}
              </a>
            </p>
          </Show>
        </Show>
      </section>
    </Page>
  );
}
