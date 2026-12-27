import { useNavigate } from '@solidjs/router';
import { For, Show } from 'solid-js';
import { badText } from '../../api/client';
import { BASE, change } from '../../api/page';
import type { AgentsData } from '../../api/shapes-settings';
import { Avatar } from '../../design/Avatar';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Time } from '../../design/Time';
import { createSettingsForm } from '../settings/form';
import { NotOffered, Part } from '../settings/parts';
import { HERE } from './api';

export default function AgentsSection(props: { data: AgentsData }) {
  return (
    <>
      <Part
        title="Your agents"
        about="An agent is an account for a program that works for you. Its commits and changes carry its own name, so everybody sees what it did. It may never do more than you, and only where you or an organisation let it in. It can’t sign in here: it uses tokens and SSH keys that you give it."
      >
        <Show
          when={props.data.agents.length > 0}
          fallback={<p class="muted">You have no agents yet.</p>}
        >
          <ul class="sheet rows things">
            <For each={props.data.agents} keyed={(agent) => agent.name}>
              {(agent) => (
                <li>
                  <Avatar account={agent().name} agent />
                  <div class="thing">
                    <span class="thing-name">
                      <a href={`${HERE}/agents/${encodeURIComponent(agent().name)}`}>
                        {agent().name}
                      </a>
                      <Show when={agent().disabled}>
                        <span class="label">Disabled</span>
                      </Show>
                    </span>
                    <Show when={agent().full_name}>
                      <span class="muted">
                        <bdi>{agent().full_name}</bdi>
                      </span>
                    </Show>
                    <Show when={agent().description}>
                      <span class="muted">
                        <bdi>{agent().description}</bdi>
                      </span>
                    </Show>
                  </div>
                  <span class="muted">
                    Made <Time at={agent().created_at} />
                  </span>
                </li>
              )}
            </For>
          </ul>
        </Show>
      </Part>
      <Part title="Make an agent">
        <Show
          when={props.data.agents.length < props.data.most}
          fallback={
            <NotOffered>You have {props.data.most} agents, and that is the most.</NotOffered>
          }
        >
          <Make />
        </Show>
      </Part>
    </>
  );
}

function Make() {
  const navigate = useNavigate();
  const { busy, at, submit, keep } = createSettingsForm<
    'agent-name' | 'agent-full-name' | 'agent-about'
  >({
    check: (values) =>
      values['agent-name'].trim()
        ? undefined
        : { at: 'agent-name', text: 'Enter a name for the agent.' },
    send: async (values) => {
      const name = values['agent-name'].trim();
      await change(
        'POST',
        `${BASE}/agents`,
        {
          name,
          full_name: values['agent-full-name'].trim(),
          description: values['agent-about'].trim(),
        },
        { forget: [HERE] },
      );
      navigate(`${HERE}/agents/${encodeURIComponent(name)}`);
    },
    saved: 'The agent is made. Now give it a token or a key.',
    explain: (error) => {
      if (![409, 422].includes(error.status)) return undefined;
      const field =
        badText(error) === 'full-name'
          ? 'agent-full-name'
          : badText(error) === 'description'
            ? 'agent-about'
            : 'agent-name';
      return { at: field, text: error.message };
    },
  });
  return (
    <form class="form" ref={keep} onSubmit={submit} novalidate>
      <FormError text={at('form')} />
      <TextField
        name="agent-name"
        label="Account name"
        exact
        hint="Letters and digits, with - _ or . between them."
        error={at('agent-name')}
      />
      <TextField name="agent-full-name" label="Full name" error={at('agent-full-name')} />
      <TextField
        name="agent-about"
        label="Description"
        hint="What it does for you."
        error={at('agent-about')}
      />
      <SendButton busy={busy()}>Make the agent</SendButton>
    </form>
  );
}
