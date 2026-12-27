import { Show } from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/front';
import type { FrontData } from '../../api/shapes-people';
import { Heading, Page } from '../../app/Page';
import { RepositoryRows } from '../explore/Repositories';

/** What a stranger finds: whose server this is, the way in, and what is public. */
export default function Front(props: { data: FrontData }) {
  return (
    <Page title={props.data.host} heading="own">
      <section class="front on-scarlet">
        <div class="front-words">
          <Heading class="headline address">{props.data.host}</Heading>
          <p class="lead">{t.lead}</p>
          <div class="choices">
            <a class="button large" href="/user/login">
              {common.signIn}
            </a>
            <a class="button large quiet" href="/explore/repos">
              {common.explore}
            </a>
          </div>
        </div>
      </section>
      <section class="front-list stack">
        <h2 class="title">{t.publicRepositories}</h2>
        <Show when={props.data.repositories.length > 0} fallback={<p>{t.none}</p>}>
          <RepositoryRows items={props.data.repositories} />
          <Show when={props.data.total > props.data.repositories.length}>
            <p>
              <a href="/explore/repos">{t.all({ count: props.data.total })}</a>
            </p>
          </Show>
        </Show>
      </section>
    </Page>
  );
}
