import * as t from '#texts/account-settings';
import type { TokensData } from '../../api/shapes-settings';
import { Part } from '../settings/parts';
import { AddToken, TokenList } from './Tokens';

export default function TokensSection(props: { data: TokensData }) {
  return (
    <>
      <Part title={t.yourTokens} about={t.yourTokensAbout}>
        <TokenList account={props.data.name} tokens={props.data.tokens} none={t.noTokens} />
      </Part>
      <Part title={t.makeTokenTitle}>
        <AddToken account={props.data.name} />
      </Part>
    </>
  );
}
