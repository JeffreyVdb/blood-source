import * as t from '#texts/account-settings';
import type { KeysData } from '../../api/shapes-settings';
import { Part } from '../settings/parts';
import { AddKey, HowToMakeOne, KeyList } from './Keys';

export default function KeysSection(props: { data: KeysData }) {
  return (
    <>
      <Part title={t.yourKeys} about={t.yourKeysAbout}>
        <KeyList account={props.data.name} keys={props.data.keys} none={t.noKeys} />
      </Part>
      <Part title={t.addKeyTitle}>
        <AddKey account={props.data.name} />
        <HowToMakeOne />
      </Part>
    </>
  );
}
