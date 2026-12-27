import { useNavigate } from '@solidjs/router';
import { createSignal, Show } from 'solid-js';
import * as t from '#texts/account-settings';
import { BASE, change, forgetOnLeaving } from '../../api/page';
import type { AgentData } from '../../api/shapes-settings';
import { accountAddress } from '../../app/addresses';
import { ConfirmByName } from '../../design/ConfirmByName';
import { toast } from '../../design/toast';
import { Part } from '../settings/parts';
import { HERE } from './api';
import { AddKey, KeyList } from './Keys';
import { AddToken, TokenList } from './Tokens';

/** `/user/settings/agents/{name}`: what one agent gets in with. */
export default function AgentSection(props: { data: AgentData }) {
  const navigate = useNavigate();
  const [asking, setAsking] = createSignal(false);
  const name = () => props.data.agent.name;
  const remove = async () => {
    const gone = name();
    await change('DELETE', `${BASE}/agents/${encodeURIComponent(gone)}`, undefined, { forget: [] });
    setAsking(false);
    toast(t.agentDeleted({ name: gone }));
    forgetOnLeaving();
    navigate(`${HERE}/agents`);
  };
  return (
    <>
      <div class="agent-head">
        <p>
          <a href={`${HERE}/agents`}>{t.yourAgents}</a> / <strong>{name()}</strong>
        </p>
        <Show when={props.data.agent.description}>
          <p class="prose">
            <bdi>{props.data.agent.description}</bdi>
          </p>
        </Show>
        <Show when={props.data.agent.disabled}>
          <p class="notice">{t.agentDisabled}</p>
        </Show>
        <p class="muted prose">
          {t.agentWhere({ agent: () => <a href={accountAddress(name())}>{name()}</a> })}
        </p>
      </div>
      <Part title={t.agentTokens}>
        <TokenList account={name()} tokens={props.data.tokens} none={t.agentNoTokens} />
        <h3>{t.agentMakeToken}</h3>
        <AddToken account={name()} agent />
      </Part>
      <Part title={t.agentKeys}>
        <KeyList account={name()} keys={props.data.keys} none={t.agentNoKeys} />
        <h3>{t.agentAddKey}</h3>
        <AddKey account={name()} />
      </Part>
      <Part title={t.deleteAgentTitle} about={t.deleteAgentAbout}>
        <button class="button quiet" type="button" onClick={() => setAsking(true)}>
          {t.deleteAgent}
        </button>
      </Part>
      <Show when={asking()}>
        <ConfirmByName
          title={t.deleteAgentQuestion}
          name={name()}
          action={t.deleteAgent}
          act={remove}
          onClose={() => setAsking(false)}
        >
          <p>{t.deleteAgentQuestionAbout}</p>
        </ConfirmByName>
      </Show>
    </>
  );
}
