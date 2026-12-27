import { useLocation, useNavigate } from '@solidjs/router';
import { onSettled, Show, untrack } from 'solid-js';
import { NothingHere } from '../../app/Refused';
import { elsewhere } from './elsewhere';

/** What no other page is for. An address of Forgejo that has another place here leads there. */
export default function NotFoundPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const to = untrack(() => elsewhere(location.pathname, location.search));
  onSettled(() => {
    if (to) navigate(to, { replace: true });
  });
  return (
    <Show when={!to}>
      <NothingHere />
    </Show>
  );
}
