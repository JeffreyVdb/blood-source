import * as t from '#texts/account-settings';
import { SettingsPage } from '../settings/SettingsPage';
import { SECTIONS } from './sections';

/** `/user/settings/...`: what somebody can set about their own account. */
export default function AccountSettingsPage() {
  return <SettingsPage label={t.label} home="/user/settings" sections={SECTIONS} />;
}
