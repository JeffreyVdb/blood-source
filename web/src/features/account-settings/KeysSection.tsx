import type { KeysData } from '../../api/shapes-settings';
import { Part } from '../settings/parts';
import { AddKey, HowToMakeOne, KeyList } from './Keys';

export default function KeysSection(props: { data: KeysData }) {
  return (
    <>
      <Part
        title="Your keys"
        about="With an SSH key, Git reaches your repositories without a password. Each key belongs to one account."
      >
        <KeyList account={props.data.name} keys={props.data.keys} none="You have no keys yet." />
      </Part>
      <Part title="Add a key">
        <AddKey account={props.data.name} />
        <HowToMakeOne />
      </Part>
    </>
  );
}
