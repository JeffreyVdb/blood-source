import * as t from '#texts/administration';
import { SettingsPage } from '../settings/SettingsPage';
import { SECTIONS } from './sections';

/** `/admin/...`, for administrators. Everybody else gets what a missing page gives. */
export default function AdministrationPage() {
  return <SettingsPage label={t.label} home="/admin" sections={SECTIONS} />;
}
