import { useLocation } from '@solidjs/router';
import { Page } from '../../app/Page';

export default function NotFoundPage() {
  const location = useLocation();

  return (
    <Page title="Page not found">
      <p class="lead prose">
        There is nothing at <code class="address">{location.pathname}</code>
      </p>
      <p class="prose">
        If this is the address of a repository, it can't open yet. This version of Blood Source has
        no repositories.
      </p>
      <p>
        <a href="/">Go to the start page</a>
      </p>
    </Page>
  );
}
