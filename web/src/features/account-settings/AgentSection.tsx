import { useNavigate } from '@solidjs/router';
import { createSignal, Show } from 'solid-js';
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
    toast(`The agent ${gone} is deleted.`);
    forgetOnLeaving();
    navigate(`${HERE}/agents`);
  };
  return (
    <>
      <div class="agent-head">
        <p>
          <a href={`${HERE}/agents`}>Your agents</a> / <strong>{name()}</strong>
        </p>
        <Show when={props.data.agent.description}>
          <p class="prose">
            <bdi>{props.data.agent.description}</bdi>
          </p>
        </Show>
        <Show when={props.data.agent.disabled}>
          <p class="notice">
            An administrator has disabled this agent, so its tokens and keys do not work.
          </p>
        </Show>
        <p class="muted prose">
          Add <a href={accountAddress(name())}>{name()}</a> as a collaborator to each repository
          where it should work, or as a member to an organisation.
        </p>
      </div>
      <Part title="Its tokens">
        <TokenList account={name()} tokens={props.data.tokens} none="It has no tokens yet." />
        <h3>Make a token for it</h3>
        <AddToken account={name()} agent />
      </Part>
      <Part title="Its SSH keys">
        <KeyList account={name()} keys={props.data.keys} none="It has no keys yet." />
        <h3>Add a key for it</h3>
        <AddKey account={name()} />
      </Part>
      <Part
        title="Delete the agent"
        about="Its tokens and keys stop working at once. What it did stays, under its name."
      >
        <button class="button quiet" type="button" onClick={() => setAsking(true)}>
          Delete this agent
        </button>
      </Part>
      <Show when={asking()}>
        <ConfirmByName
          title="Delete this agent?"
          name={name()}
          action="Delete this agent"
          act={remove}
          onClose={() => setAsking(false)}
        >
          <p>
            Its tokens and keys stop working at once, and its roles in repositories and
            organisations end. Its commits stay.
          </p>
        </ConfirmByName>
      </Show>
    </>
  );
}
