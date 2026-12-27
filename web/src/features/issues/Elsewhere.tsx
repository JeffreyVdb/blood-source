import { useLocation, useNavigate, useParams } from '@solidjs/router';
import { onSettled } from 'solid-js';

/** Addresses of Forgejo that have another page here: one milestone, and choosing a template. */
export default function Elsewhere() {
  const location = useLocation();
  const params = useParams<{ id?: string }>();
  const navigate = useNavigate();
  onSettled(() => {
    const to = params.id
      ? location.pathname.replace(/\/milestone\/[^/]*\/?$/, '/issues') +
        `?milestone=${encodeURIComponent(params.id)}`
      : location.pathname.replace(/\/choose\/?$/, '') + location.search;
    navigate(to, { replace: true });
  });
  return null;
}
