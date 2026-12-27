import { useRepo } from '../../app/repo';
import { useParams } from '@solidjs/router';
import { repoAddress } from '../../app/addresses';
import { SettingsPage } from '../settings/SettingsPage';
import { SECTIONS } from './sections';

/** `/{owner}/{repo}/settings/...`, for those who administer it. */
export default function RepositorySettingsPage() {
  const { repo } = useRepo();
  const params = useParams<{ owner: string; repo: string }>();
  const home = () => repoAddress(repo() ?? { owner: params.owner, name: params.repo });
  return (
    <SettingsPage
      label="Settings of the repository"
      home={`${home()}/settings`}
      sections={SECTIONS}
    />
  );
}
