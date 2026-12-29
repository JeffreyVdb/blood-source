import type { JSX } from '@solidjs/web';
import { useLocation, useNavigate } from '@solidjs/router';
import {
  createEffect,
  createMemo,
  createSignal,
  flush,
  For,
  onCleanup,
  onSettled,
  Show,
  untrack,
} from 'solid-js';
import * as t from '#texts/actions-log';
import * as common from '#texts/common';
import { setOverlay } from '../../app/overlay';
import { inWords } from '../../api/client';
import type { JobData, Step } from '../../api/shapes-actions';
import { remember, remembered, useActions } from '../../app/actions';
import { Menu } from '../../design/Menu';
import { Icon } from '../../design/Icon';
import { readRange, writeRange, type Range } from '../../design/lines';
import { Log } from './log';
import { StepLog } from './StepLog';
import { groupsOf, type Group, type Lines } from './rows';
import { askLog, theirs } from './places';

/** In a log that is this short, nothing is folded. */
const SHORT = 300;
/** The server looks through a long log for a while. Nobody goes through more than these. */
const MOST_FOUND = 1000;
const REST_MS = 300;
const TIMES = 'blood-source.log-times';

/** A step with the lines of the log that are its own. */
export interface Shown {
  step: Step;
  lines: Lines | undefined;
}

/** Where each step is in the log. Lines that came since the page was asked count too. */
function stepsWithLines(steps: Step[], log: Log): Shown[] {
  const total = log.total();
  const firsts = steps.map(({ first, number }) => first ?? log.firstOf(number));
  return steps.map((step, index) => {
    const from = firsts[index];
    if (from === undefined || from >= total) return { step, lines: undefined };
    const to = firsts.slice(index + 1).find((first) => first !== undefined && first >= from);
    return { step, lines: { from, to: Math.min(to ?? total, total) } };
  });
}

/**
 * The log of a job: each step can be folded, and so can the groups in it. Only the lines in sight are in the
 * page, so a hundred thousand of them are as fast as ten. It is as high as all of them, and the
 * window scrolls: the bar at its side says where one is.
 */
export function LogView(props: {
  data: JobData;
  job: number;
  now: number;
  navigation: JSX.Element;
}) {
  const location = useLocation();
  const navigate = useNavigate();
  const job = untrack(() => props.job);
  const log = new Log(
    askLog(
      untrack(() => props.data.repo),
      job,
    ),
    untrack(() => props.data.log.lines ?? 0),
  );
  onCleanup(() => log.stop());
  void log.findGroups();

  const isRunning = () => props.data.jobs.some((one) => one.id === job && one.state === 'running');
  createEffect(isRunning, (running) => {
    if (running && untrack(log.following) === 'off') void log.follow();
  });
  onSettled(() => {
    const seen = () => !document.hidden && log.hurry();
    const back = () => log.hurry();
    const cut = () => log.cut();
    document.addEventListener('visibilitychange', seen);
    window.addEventListener('online', back);
    window.addEventListener('offline', cut);
    return () => {
      document.removeEventListener('visibilitychange', seen);
      window.removeEventListener('online', back);
      window.removeEventListener('offline', cut);
    };
  });

  // What is open. Somebody's own choice counts more than ours.
  const [openSteps, setOpenSteps] = createSignal<ReadonlyMap<number, boolean>>(new Map());
  const [openGroups, setOpenGroups] = createSignal<ReadonlyMap<number, boolean>>(new Map());
  const steps = createMemo(() => {
    log.version();
    const own = props.data.steps;
    const all = own.length > 0 ? own : log.total() > 0 ? [WHOLE] : [];
    return stepsWithLines(all, log);
  });
  const isShort = createMemo(() => !isRunning() && log.total() <= SHORT);
  const isOpen = (step: Step) =>
    openSteps().get(step.number) ??
    (isShort() || step.result === 'failure' || step.state === 'running');
  // A step that was open because it ran stays so when it is done: nothing jumps away under a reader.
  createEffect(
    () => props.data.steps.filter(({ state }) => state === 'running').map(({ number }) => number),
    (running) => {
      const known = untrack(openSteps);
      const fresh = running.filter((number) => !known.has(number));
      if (fresh.length > 0)
        setOpenSteps((all) => new Map([...all, ...fresh.map((n) => [n, true] as const)]));
    },
  );
  const setStep = (number: number, open: boolean) =>
    setOpenSteps((all) => new Map([...all, [number, open]]));
  const groups = (lines: Lines) => groupsOf(log.marks(), lines, log.groupsEnd());
  /** The last thing in a step that failed or still runs is what people came for. */
  const isGroupOpen = (step: Step, lines: Lines) => (group: Group) =>
    openGroups().get(group.head) ??
    (isShort() ||
      (group.end === lines.to && (step.state === 'running' || step.result === 'failure')));
  const setGroup = (head: number, open: boolean) =>
    setOpenGroups((all) => new Map([...all, [head, open]]));

  // Lines that an address names.
  const marked = createMemo(() => readRange(location.hash));
  const choose = (line: number, more: boolean) => {
    const before = more ? marked() : undefined;
    const range: Range = before
      ? { from: Math.min(before.from, line), to: Math.max(before.to, line) }
      : { from: line, to: line };
    const isSame = !before && marked()?.from === line && marked()?.to === line;
    const hash = isSame ? '' : writeRange(range);
    navigate(location.pathname + location.search + hash, { replace: true, scroll: false });
  };

  /** Opens what hides a line, counted from 0, and scrolls there. */
  let box!: HTMLElement;
  const goTo = (line: number) => {
    const found = steps().find(({ lines }) => lines && line >= lines.from && line < lines.to);
    if (!found?.lines) return;
    setStep(found.step.number, true);
    const group = groups(found.lines).find(({ head, end }) => line > head && line < end);
    if (group) setGroup(group.head, true);
    flush();
    const place = box.querySelector<HTMLElement>(`[data-step="${found.step.number}"]`);
    place?.dispatchEvent(new CustomEvent('go-to-line', { detail: line }));
  };
  let went: string | undefined;
  createEffect(
    () => ({ range: marked(), hash: location.hash, isThere: (marked()?.from ?? 0) <= log.total() }),
    ({ range, hash, isThere }) => {
      if (!range || !isThere || went === hash) return;
      const isFirst = went === undefined;
      went = hash;
      // A click on a number is where one is already.
      if (isFirst) requestAnimationFrame(() => goTo(range.from - 1));
    },
  );

  // The search. It asks the server, because the page has only what is in sight.
  const [words, setWords] = createSignal('');
  const [found, setFound] = createSignal<{ found: number[]; more: boolean }>();
  const [at, setAt] = createSignal(0);
  const [wrong, setWrong] = createSignal<string>();
  let field!: HTMLInputElement;
  createEffect(words, (words) => {
    setFound(undefined);
    setWrong(undefined);
    if (!words) return;
    const over = new AbortController();
    const timer = setTimeout(() => {
      log.search(words, MOST_FOUND, over.signal).then(
        (answer) => {
          setFound(answer);
          setAt(0);
          flush();
          if (answer.found[0] !== undefined) goTo(answer.found[0]);
        },
        (error: unknown) => {
          if (!over.signal.aborted) setWrong(inWords(error));
        },
      );
    }, REST_MS);
    return () => {
      clearTimeout(timer);
      over.abort();
    };
  });
  const step = (by: number) => {
    const all = found()?.found ?? [];
    if (all.length === 0) return;
    const next = (at() + by + all.length) % all.length;
    setAt(next);
    flush();
    goTo(all[next]!);
  };
  const clear = () => {
    field.value = '';
    setWords('');
  };
  const counted = () => {
    const now = found();
    if (!now) return words() && !wrong() ? t.searching : '';
    if (now.found.length === 0) return t.notFound;
    return (now.more ? t.foundMore : t.found)({ number: at() + 1, all: now.found.length });
  };

  const [hasTimes, setTimes] = createSignal(remembered(TIMES) !== null);
  const turnTimes = () => {
    const on = !hasTimes();
    setTimes(on);
    remember(TIMES, on ? '1' : null);
  };
  const areAllOpen = () => steps().every(({ step, lines }) => !lines || isOpen(step));
  const turnAll = () => {
    const open = !areAllOpen();
    setOpenSteps(new Map(steps().map(({ step }) => [step.number, open])));
    if (!open) setOpenGroups(new Map());
  };
  const download = () => `${theirs(props.data.repo)}/jobs/${job}/logs`;

  useActions(() => [
    {
      words: t.search,
      group: t.thisLog,
      icon: 'search',
      keys: '/',
      run: () => field.focus(),
    },
    { words: t.toTheEnd, group: t.thisLog, icon: 'down', keys: 'e', run: () => follow() },
  ]);

  // The end. New lines move the page only for those who are there already.
  let end!: HTMLElement;
  const [isAtEnd, setAtEnd] = createSignal(false);
  const look = () => setAtEnd(end.getBoundingClientRect().bottom <= window.innerHeight + 60);
  const toEnd = () => end.scrollIntoView({ block: 'end' });
  const follow = () => {
    const last = steps().findLast(({ lines }) => lines);
    if (last) setStep(last.step.number, true);
    flush();
    toEnd();
    // Rows above it can get another height once more. Then it is still the end.
    requestAnimationFrame(() => {
      toEnd();
      look();
    });
  };
  onSettled(() => {
    window.addEventListener('scroll', look, { passive: true });
    return () => window.removeEventListener('scroll', look);
  });
  createEffect(log.total, () => {
    if (untrack(isAtEnd) && window.scrollY > 0) requestAnimationFrame(toEnd);
  });
  const isLive = () => ['live', 'lost'].includes(log.following());

  return (
    <section class="sheet act-log" aria-labelledby="log" ref={(element) => (box = element)}>
      <header class="act-log-tools">
        <h2 id="log" class="sr" tabindex="-1">
          {t.title}
        </h2>
        {props.navigation}
        <search class="act-search">
          <Icon name="search" />
          <input
            ref={(element) => (field = element)}
            class="input"
            type="search"
            aria-label={t.search}
            placeholder={t.search}
            autocomplete="off"
            autocapitalize="none"
            spellcheck="false"
            onInput={(event) => setWords(event.currentTarget.value.trim())}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                event.preventDefault();
                step(event.shiftKey ? -1 : 1);
              } else if (event.key === 'Escape' && words()) {
                event.preventDefault();
                clear();
              }
            }}
          />
        </search>
        <span class="act-counted num" role="status">
          {counted()}
        </span>
        <Show when={(found()?.found.length ?? 0) > 1}>
          <button class="icon-button" type="button" aria-label={t.before} onClick={() => step(-1)}>
            <span class="act-up">
              <Icon name="down" />
            </span>
          </button>
          <button class="icon-button" type="button" aria-label={t.after} onClick={() => step(1)}>
            <Icon name="down" />
          </button>
        </Show>
        <Menu
          class="icon-button act-options"
          align="end"
          label={t.tools}
          button={<Icon name="more" />}
        >
          {(close) => (
            <>
              <button
                type="button"
                aria-pressed={hasTimes() ? 'true' : 'false'}
                onClick={() => {
                  close();
                  turnTimes();
                }}
              >
                <Icon name="history" />
                {t.times}
                <Show when={hasTimes()}>
                  <Icon name="check" />
                </Show>
              </button>
              <button
                type="button"
                onClick={() => {
                  close();
                  turnAll();
                }}
              >
                <Icon name="unfold" />
                {areAllOpen() ? t.foldAll : t.unfoldAll}
              </button>
              <button
                type="button"
                onClick={() => {
                  close();
                  setOverlay('font');
                }}
              >
                <Icon name="gear" />
                {common.codeFont}
              </button>
              <a href={download()} download>
                <Icon name="download" />
                {t.download}
              </a>
            </>
          )}
        </Menu>
      </header>
      <Show when={wrong() ?? (log.trouble() && inWords(log.trouble()))}>
        {(words) => (
          <p class="error act-log-note" role="alert">
            <Icon name="issue" />
            {words()}
          </p>
        )}
      </Show>
      <Show when={log.groupsEnd()}>
        {(line) => <p class="muted act-log-note">{t.manyGroups({ line: line() + 1 })}</p>}
      </Show>
      <div class="act-steps">
        <For each={steps()} keyed={({ step }) => step.number}>
          {(shown) => (
            <StepLog
              shown={shown()}
              log={log}
              now={props.now}
              isOpen={isOpen(shown().step)}
              onTurn={(open) => setStep(shown().step.number, open)}
              groups={shown().lines ? groups(shown().lines!) : []}
              isGroupOpen={isGroupOpen(shown().step, shown().lines ?? { from: 0, to: 0 })}
              onGroup={setGroup}
              hasTimes={hasTimes()}
              words={found() ? words() : ''}
              hit={found()?.found[at()]}
              marked={marked()}
              onChoose={choose}
            />
          )}
        </For>
      </div>
      <div class="act-log-end" ref={(element) => (end = element)} role="status">
        <Show when={log.following() === 'lost'}>
          <span class="state">
            <Icon name="wait" />
            {t.lost}
          </span>
        </Show>
        <Show when={log.following() === 'gone'}>{t.goneNow}</Show>
        <Show when={log.following() === 'live'}>
          <span class="muted">{log.total() > 0 ? t.goesOn : t.nothingYet}</span>
        </Show>
      </div>
      <Show when={isLive() && !isAtEnd() && log.total() > 0}>
        <div class="act-follow">
          <button class="button quiet" type="button" onClick={follow}>
            <Icon name="down" />
            {t.follow}
          </button>
        </div>
      </Show>
    </section>
  );
}

/** For a log whose steps nobody told us about. */
const WHOLE: Step = {
  number: -1,
  name: t.allLines,
  state: 'done',
  result: 'success',
  started_at: null,
  finished_at: null,
  first: 0,
  lines: 0,
};
