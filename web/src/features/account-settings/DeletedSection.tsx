import * as t from '#texts/account-settings';
import type { DeletedData } from '../../api/shapes-settings';
import { Part } from '../settings/parts';
import { DeletedRepositories } from '../settings/DeletedRepositories';

export default function DeletedSection(props: { data: DeletedData }) {
  return (
    <Part title={t.canBeRestored} about={t.canBeRestoredAbout}>
      <DeletedRepositories repositories={props.data.repositories} none={t.nothingDeleted} />
    </Part>
  );
}
