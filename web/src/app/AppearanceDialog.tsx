import * as t from '#texts/common';
import { Dialog } from '../design/Dialog';
import Appearance from '../features/account-settings/Appearance';

export default function AppearanceDialog(props: { onClose: () => void }) {
  return (
    <Dialog title={t.appearance} onClose={props.onClose}>
      <Appearance />
    </Dialog>
  );
}
