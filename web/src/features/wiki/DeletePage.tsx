import { useNavigate } from '@solidjs/router';
import * as t from '#texts/wiki';
import type { Repo } from '../../api/shapes';
import type { WikiShown } from '../../api/shapes-wiki';
import { forgetOnLeaving } from '../../api/page';
import { Confirm } from '../settings/parts';
import { deletePage, wikiAddress } from './api';

export default function DeletePage(props: { repo: Repo; page: WikiShown; onClose: () => void }) {
  const navigate = useNavigate();
  const remove = async () => {
    const { repo, page } = props;
    await deletePage(repo, page.link, page.sha);
    // Its page is on the screen, and there is no answer about it any more.
    forgetOnLeaving();
    navigate(wikiAddress(repo));
  };
  return (
    <Confirm
      title={t.deletePage}
      action={t.deletePage}
      done={t.deleted}
      act={remove}
      onClose={() => props.onClose()}
    >
      <p>{t.deleteAbout({ title: props.page.title })}</p>
    </Confirm>
  );
}
