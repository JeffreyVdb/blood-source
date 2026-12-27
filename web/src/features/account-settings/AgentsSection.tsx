import { useNavigate } from '@solidjs/router';
import { For, Show } from 'solid-js';
import * as t from '#texts/account-settings';
import * as settings from '#texts/settings';
import * as fields from '#texts/fields';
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
      <Part title={t.yourAgents} about={t.yourAgentsAbout}>
        <Show when={props.data.agents.length > 0} fallback={<p class="muted">{t.noAgents}</p>}>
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
                        <span class="label">{settings.disabled}</span>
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
                    {t.agentMadeAt({ time: () => <Time at={agent().created_at} /> })}
                  </span>
                </li>
              )}
            </For>
          </ul>
        </Show>
      </Part>
      <Part title={t.makeAgentTitle}>
        <Show
          when={props.data.agents.length < props.data.most}
          fallback={<NotOffered>{t.mostAgents({ count: props.data.most })}</NotOffered>}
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
      values['agent-name'].trim() ? undefined : { at: 'agent-name', text: t.enterAgentName },
    send: (values) =>
      change(
        'POST',
        `${BASE}/agents`,
        {
          name: values['agent-name'].trim(),
          full_name: values['agent-full-name'].trim(),
          description: values['agent-about'].trim(),
        },
        { forget: [''] },
      ),
    leaves: (values) =>
      navigate(`${HERE}/agents/${encodeURIComponent(values['agent-name'].trim())}`),
    saved: t.agentMade,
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
        label={fields.accountName}
        exact
        hint={settings.accountNameHint}
        error={at('agent-name')}
      />
      <TextField name="agent-full-name" label={fields.fullName} error={at('agent-full-name')} />
      <TextField
        name="agent-about"
        label={fields.description}
        hint={t.agentDescriptionHint}
        error={at('agent-about')}
      />
      <SendButton busy={busy()}>{t.makeAgent}</SendButton>
    </form>
  );
}
