import type { DeletedData } from '../../api/shapes-settings';
import { Part } from '../settings/parts';
import { DeletedRepositories } from '../settings/DeletedRepositories';

export default function DeletedSection(props: { data: DeletedData }) {
  return (
    <Part
      title="Can still be restored"
      about="Yours, those of your agents and those of organisations that you own. They come back with everything that was in them."
    >
      <DeletedRepositories
        repositories={props.data.repositories}
        none="You have deleted nothing in the last 30 days."
      />
    </Part>
  );
}
