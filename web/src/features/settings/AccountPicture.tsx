import { avatarOf } from '../../app/avatars';
import { changedPicture } from '../../app/load-avatars';
import { Avatar } from '../../design/Avatar';
import { PictureForm } from './PictureForm';

/** The picture of a person or an organisation, to change it. */
export function AccountPicture(props: { account: string; name: string; api: string }) {
  return (
    <PictureForm
      api={props.api}
      has={avatarOf(props.account) !== undefined}
      forget={[]}
      changed={() => changedPicture(props.account)}
    >
      <Avatar account={props.account} name={props.name} large />
    </PictureForm>
  );
}
