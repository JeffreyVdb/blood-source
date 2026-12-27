import { SettingsPage } from '../settings/SettingsPage';
import { SECTIONS } from './sections';

/** `/user/settings/...`: what somebody can set about their own account. */
export default function AccountSettingsPage() {
  return <SettingsPage label="Your settings" home="/user/settings" sections={SECTIONS} />;
}
