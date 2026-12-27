import type { TokensData } from '../../api/shapes-settings';
import { Part } from '../settings/parts';
import { AddToken, TokenList } from './Tokens';

export default function TokensSection(props: { data: TokensData }) {
  return (
    <>
      <Part
        title="Your tokens"
        about="A token stands for you in a program: as the password for Git over HTTP, or for the API. It can’t change how you sign in, and it can never do more than you."
      >
        <TokenList
          account={props.data.name}
          tokens={props.data.tokens}
          none="You have no tokens yet."
        />
      </Part>
      <Part title="Make a token">
        <AddToken account={props.data.name} />
      </Part>
    </>
  );
}
