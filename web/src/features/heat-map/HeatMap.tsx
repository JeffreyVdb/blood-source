import { useLocation, useNavigate } from '@solidjs/router';
import * as t from '#texts/heat-map';
import { number } from '../../app/language';
import {
  createEffect,
  createMemo,
  createSignal,
  createUniqueId,
  For,
  Repeat,
  Show,
} from 'solid-js';
import type { Activity } from '../../api/shapes-people';
import { withQuery } from '../../app/query';
import { hash } from '../../design/Avatar';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { DayRepositories } from './DayRepositories';
import {
  byMonth,
  commitsInWords,
  dayInFull,
  dayInWords,
  dayPlain,
  daysOf,
  monthsOf,
  step,
  stepWords,
  summary,
  weekdays,
  type Day,
  type Scale,
} from './days';
import '../../../../ui/heat.css';

/** From one day to the next, in pixels, and between the cells and the wall. */
const PITCH = { large: 19, small: 14 };
const EDGE = 11;
const MONTHS = 24;
/** The radius of a cell by its level, for a pitch of 1. A day without commits is a speck. */
const RADIUS = [0.07, 0.15, 0.215, 0.285, 0.355, 0.43];
const LEVELS = [1, 2, 3, 4, 5];

/**
 * The commits of a year as cells in a vessel, one to a day: more commits, larger and brighter.
 * The end is closed if it is today, as the tip of a branch is, and open where time goes on. It is
 * one stop for the Tab key; the arrow keys go from day to day.
 */
export function HeatMap(props: {
  /** Whose it is. */
  name: string;
  activity: Activity;
  /** An organisation has a smaller one, with steps for many people. */
  organisation?: boolean;
}) {
  const location = useLocation();
  const navigate = useNavigate();
  const id = createUniqueId();
  const scale = (): Scale => (props.organisation ? 'many' : 'one');
  const pitch = () => (props.organisation ? PITCH.small : PITCH.large);
  const days = createMemo(() => daysOf(props.activity, scale()));
  const weeks = () => (days().at(-1)?.week ?? 0) + 1;
  const size = () => ({ width: weeks() * pitch() + 2 * EDGE, height: 7 * pitch() + 2 * EDGE });
  // A year that is over goes on into the next one.
  const isOver = () => props.activity.to === `${props.activity.year}-12-31`;

  // The day with the keyboard, and the one with the tooltip.
  const [at, setAt] = createSignal<string>();
  const [told, setTold] = createSignal<string>();
  const index = createMemo(() => {
    const found = days().findIndex((day) => day.date === at());
    return found < 0 ? days().length - 1 : found;
  });
  const toldDay = () => days().find((day) => day.date === told());
  const chosen = () => {
    const date = /^#day-(\d{4}-\d{2}-\d{2})$/.exec(location.hash)?.[1];
    return days().find((day) => day.date === date && day.commits > 0)?.date;
  };

  let scroller: HTMLElement | undefined;
  let svg: SVGSVGElement | undefined;
  // The newest days are what one comes for. On a phone the older ones lie to the left.
  createEffect(
    () => [props.activity.from, props.activity.to],
    () => {
      if (scroller) scroller.scrollLeft = scroller.scrollWidth;
    },
  );
  createEffect(told, (now) => {
    if (!now) return;
    const hide = (event: KeyboardEvent) => event.key === 'Escape' && setTold(undefined);
    window.addEventListener('keydown', hide);
    return () => window.removeEventListener('keydown', hide);
  });

  const x = (day: Day) => EDGE + (day.week + 0.5) * pitch();
  const y = (day: Day) => EDGE + (day.weekday + 0.5) * pitch();
  const under = (event: PointerEvent | MouseEvent): Day | undefined => {
    const box = svg?.getBoundingClientRect();
    if (!box) return undefined;
    const week = Math.floor((event.clientX - box.left - EDGE) / pitch());
    const weekday = Math.floor((event.clientY - box.top - EDGE) / pitch());
    if (weekday < 0 || weekday > 6) return undefined;
    return days()[week * 7 + weekday - (days()[0]?.weekday ?? 0)];
  };
  const choose = (day: Day | undefined) => {
    if (!day || day.commits === 0) return;
    const to = day.date === chosen() ? '' : `#day-${day.date}`;
    navigate(location.pathname + location.search + to, { replace: true, scroll: false });
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      choose(days()[index()]);
      return;
    }
    const day = days()[step(index(), event.key, days().length) ?? -1];
    if (!day) return;
    event.preventDefault();
    setAt(day.date);
    setTold(day.date);
    const cell = svg?.querySelector<SVGElement>(`[data-day="${day.date}"]`);
    cell?.focus({ preventScroll: true });
    cell?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  };

  return (
    <section class={['heat', { small: props.organisation }]} aria-labelledby={id}>
      <header class="heat-head">
        <h2 class="title" id={id}>
          {t.title}
        </h2>
        <p>{summary(props.activity)}</p>
        <Show when={props.activity.years.length > 0}>
          <div class="heat-years">
            <Years activity={props.activity} />
          </div>
        </Show>
      </header>
      <Show when={props.activity.days.length > 0} fallback={<EmptyVessel />}>
        <div class="heat-map">
          <div class="heat-weekdays" aria-hidden="true">
            <For each={weekdays()}>
              {(weekday, row) => <span>{row() % 2 ? '' : weekday.short}</span>}
            </For>
          </div>
          <div
            class="heat-scroll"
            ref={(element) => (scroller = element)}
            onScroll={() => svg?.matches(':focus-within') || setTold(undefined)}
          >
            <svg class="heat-months" width={size().width} height={MONTHS} aria-hidden="true">
              <For each={monthsOf(days())}>
                {(month) => (
                  <text x={EDGE + month.week * pitch()} y="15">
                    {month.words}
                  </text>
                )}
              </For>
            </svg>
            <svg
              ref={(element) => (svg = element)}
              class="heat-vessel"
              width={size().width}
              height={size().height}
              role="grid"
              aria-label={t.label({ name: props.name })}
              aria-describedby={`${id}-how`}
              onKeyDown={onKeyDown}
              onPointerMove={(event) =>
                event.pointerType !== 'touch' && setTold(under(event)?.date)
              }
              onPointerLeave={() => setTold(undefined)}
              onClick={(event) => {
                const day = under(event);
                if (day) setAt(day.date);
                choose(day);
              }}
              onFocusIn={(event) => setTold((event.target as SVGElement).dataset.day)}
              onFocusOut={() => setTold(undefined)}
            >
              <Vessel {...size()} closed={!isOver()} />
              <For each={weekdays()}>
                {(weekday, row) => (
                  <g role="row" aria-label={weekday.words}>
                    <For each={days().filter((day) => day.weekday === row())}>
                      {(day) => (
                        <Cell
                          day={day}
                          x={x(day)}
                          y={y(day)}
                          pitch={pitch()}
                          current={days()[index()]?.date === day.date}
                          chosen={chosen() === day.date}
                        />
                      )}
                    </For>
                  </g>
                )}
              </For>
              <Show when={toldDay()}>
                {(day) => <Ring class="heat-told" x={x(day())} y={y(day())} pitch={pitch()} />}
              </Show>
              <Show when={days().find((day) => day.date === chosen())}>
                {(day) => <Ring class="heat-chosen" x={x(day())} y={y(day())} pitch={pitch()} />}
              </Show>
            </svg>
          </div>
          <Show when={toldDay()}>
            {(day) => <Told day={day()} at={() => leftOf(svg, x(day()))} />}
          </Show>
        </div>
        <p class="sr" id={`${id}-how`}>
          {t.how}
        </p>
        <Show when={chosen()}>
          {(date) => (
            <DayRepositories
              name={props.name}
              date={date()}
              onClose={() => choose(days().find((day) => day.date === date()))}
            />
          )}
        </Show>
        <div class="heat-foot">
          <Legend scale={scale()} />
          <Show when={props.activity.days.length > 0}>
            <Months activity={props.activity} />
          </Show>
        </div>
      </Show>
    </section>
  );
}

/** Where a point of the drawing is, from the left edge of the part around it. */
function leftOf(svg: SVGSVGElement | undefined, x: number): number {
  const around = svg?.closest('.heat-map');
  if (!svg || !around) return 0;
  return svg.getBoundingClientRect().left - around.getBoundingClientRect().left + x;
}

/** The dark vessel. Its walls run on to the left, where the years before are. */
function Vessel(props: { width: number; height: number; closed: boolean }) {
  const wall = 3;
  const round = 24;
  const outline = () => {
    const [w, h] = [props.width, props.height];
    return props.closed
      ? `M0 ${wall / 2}H${w - round - wall / 2}a${round} ${round} 0 0 1 ${round} ${round}V${h - round - wall / 2}a${round} ${round} 0 0 1 ${-round} ${round}H0`
      : `M0 ${wall / 2}H${w}M${w} ${h - wall / 2}H0`;
  };
  return (
    <g aria-hidden="true">
      <Show
        when={props.closed}
        fallback={<rect class="heat-inside" width={props.width} height={props.height} />}
      >
        <path class="heat-inside" d={`${outline()}Z`} />
      </Show>
      <path class="heat-wall" d={outline()} stroke-width={wall} />
    </g>
  );
}

function Cell(props: {
  day: Day;
  x: number;
  y: number;
  pitch: number;
  current: boolean;
  chosen: boolean;
}) {
  const radius = () => (RADIUS[props.day.level] ?? 0) * props.pitch;
  // No two cells are alike, and none is a perfect circle. The same day always looks the same.
  const odd = () => hash(props.day.date);
  return (
    <ellipse
      class={`flow-${props.day.level}`}
      role="gridcell"
      data-day={props.day.date}
      tabindex={props.current ? 0 : -1}
      aria-label={dayInWords(props.day)}
      aria-selected={props.chosen ? 'true' : undefined}
      cx={props.x}
      cy={props.y}
      rx={radius() * (1 + (odd() % 9) / 100)}
      ry={radius() * (1 - ((odd() >>> 4) % 9) / 100)}
      transform={`rotate(${odd() % 180} ${props.x} ${props.y})`}
    />
  );
}

function Ring(props: { class: string; x: number; y: number; pitch: number }) {
  return (
    <circle
      class={props.class}
      cx={props.x}
      cy={props.y}
      r={props.pitch * 0.56}
      aria-hidden="true"
    />
  );
}

/** What a day says. It stands above the vessel, so it never covers the days around. */
function Told(props: { day: Day; at: () => number }) {
  let box: HTMLElement | undefined;
  createEffect(
    () => props.day.date,
    () => {
      if (!box) return;
      const room = (box.parentElement?.clientWidth ?? 0) - box.offsetWidth;
      const left = Math.max(0, Math.min(room, props.at() - box.offsetWidth / 2));
      box.style.setProperty('left', `${left}px`);
    },
  );
  return (
    // The name of the cell says the same to a screen reader.
    <p class="heat-told-words" aria-hidden="true" ref={(element) => (box = element)}>
      <strong>{commitsInWords(props.day.commits)}</strong> {dayInFull(props.day.date)}
    </p>
  );
}

/** The last 12 months, or one of the years with commits. */
function Years(props: { activity: Activity }) {
  const location = useLocation();
  const words = () => (props.activity.year ? String(props.activity.year) : t.lastYear);
  const link = (year: number | null) =>
    withQuery(location, { year: year ? String(year) : undefined });
  return (
    <Menu
      align="end"
      label={props.activity.year ? t.period({ year: words() }) : t.periodLastYear}
      button={
        <>
          {words()}
          <Icon name="down" />
        </>
      }
    >
      <a class="pick" href={link(null)} aria-current={props.activity.year ? undefined : 'true'}>
        {t.lastYear}
        {props.activity.year ? null : <Icon name="check" />}
      </a>
      <For each={props.activity.years}>
        {(year) => (
          <a
            class="pick"
            href={link(year)}
            aria-current={props.activity.year === year ? 'true' : undefined}
          >
            {year}
            {props.activity.year === year ? <Icon name="check" /> : null}
          </a>
        )}
      </For>
    </Menu>
  );
}

const KEY = { pitch: 48, height: 27 };

/** Nothing happened: a pale vessel without a cell in it. */
function EmptyVessel() {
  return <div class="heat-none" aria-hidden="true" />;
}

/** What size and brightness mean: a short vessel with one cell of each. */
function Legend(props: { scale: Scale }) {
  const width = 5 * KEY.pitch;
  return (
    <figure class="heat-legend">
      <figcaption class="small">{t.key}</figcaption>
      <svg
        width={width}
        height="46"
        role="img"
        aria-label={t.keyLabel({ steps: stepWords(props.scale).join(', ') })}
      >
        <rect class="heat-inside" width={width} height={KEY.height} rx={KEY.height / 2} />
        <Repeat count={5}>
          {(at) => (
            <>
              <circle
                class={`flow-${LEVELS[at]}`}
                cx={(at + 0.5) * KEY.pitch}
                cy={KEY.height / 2}
                r={(RADIUS[at + 1] ?? 0) * PITCH.large}
              />
              <text x={(at + 0.5) * KEY.pitch} y="42" text-anchor="middle">
                {stepWords(props.scale)[at]}
              </text>
            </>
          )}
        </Repeat>
      </svg>
    </figure>
  );
}

/** The same as numbers, for whoever reads those more easily. */
function Months(props: { activity: Activity }) {
  return (
    <details class="heat-table">
      <summary>{t.showTable}</summary>
      <div class="sheet table">
        <table>
          <thead>
            <tr>
              <th scope="col">{t.month}</th>
              <th scope="col" class="num">
                {t.commitsColumn}
              </th>
              <th scope="col" class="num">
                {t.daysColumn}
              </th>
              <th scope="col">{t.busiest}</th>
            </tr>
          </thead>
          <tbody>
            <For each={byMonth(props.activity)}>
              {(month) => (
                <tr>
                  <th scope="row">{month.words}</th>
                  <td class="num">{number(month.commits)}</td>
                  <td class="num">{month.days}</td>
                  <td>
                    {month.most
                      ? t.busiestDay({
                          day: dayPlain(month.most.date),
                          count: month.most.commits,
                        })
                      : ''}
                  </td>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </div>
    </details>
  );
}
