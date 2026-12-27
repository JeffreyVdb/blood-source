import { SettingsPage } from '../settings/SettingsPage';
import { SECTIONS } from './sections';

/** `/admin/...`, for administrators. Everybody else gets what a missing page gives. */
export default function AdministrationPage() {
  return <SettingsPage label="Administration" home="/admin" sections={SECTIONS} />;
}
