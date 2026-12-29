import { useNavigate } from '@solidjs/router';
import * as repository from '#texts/repository';
import * as t from '#texts/repository-find';
import { createMemo, createSignal, For, onSettled } from 'solid-js';
import { ApiError, getJson, inWords } from '../../api/client';
import { BASE, fetchPage } from '../../api/page';
import type { Point, Repo } from '../../api/shapes';
import { pointAddress, pointName, repoAddress } from '../../app/addresses';
import { Dialog } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { Picker, type Choice } from '../../design/Picker';
import { findPaths, preparePaths, type Match, type Paths } from './match';

const SHOWN = 50;

interface Files extends Paths {
  complete: boolean;
}

/** The lists of the last commits somebody searched in. A list never changes. */
const known = new Map<string, Promise<Files>>();
const MOST_KNOWN = 4;

/** All paths of a commit, asked for once. The file tree uses the same list. */
export function filesOf(repo: Repo, commit: string): Promise<Files> {
  const key = `${repo.id}/${commit}`;
  const before = known.get(key);
  if (before) return before;
  const files = getJson(`${BASE}/repos${repoAddress(repo)}/files?commit=${commit}`, {
    read: (json) => {
      const { paths, complete } = json as { paths: string[]; complete: boolean };
      return { ...preparePaths(paths), complete };
    },
    timeout: 60_000,
  });
  known.set(key, files);
  files.catch(() => known.delete(key));
  const [oldest] = known.keys();
  if (known.size > MOST_KNOWN && oldest) known.delete(oldest);
  return files;
}

/** Goes to a file by some letters of its path. */
export default function GoToFile(props: { repo: Repo; point?: Point; onClose: () => void }) {
  const navigate = useNavigate();
  const [text, setText] = createSignal('');
  const [files, setFiles] = createSignal<Files>();
  const [point, setPoint] = createSignal<Point>();
  const [error, setError] = createSignal('');

  const load = async () => {
    // Pages such as the list of branches are not about a commit. Then it is the default branch.
    const at =
      props.point ?? (await fetchPage<{ point?: Point }>(repoAddress(props.repo))).data?.point;
    if (!at) throw new ApiError('status', t.noFiles);
    setPoint(at);
    setFiles(await filesOf(props.repo, at.commit));
  };
  const again = () => {
    setError('');
    load().catch((error) => setError(inWords(error)));
  };
  onSettled(again);

  const matches = createMemo(() => {
    const all = files();
    return all ? findPaths(all, text(), SHOWN) : [];
  });
  const choices = (): Choice[] => {
    const at = point();
    return at
      ? matches().map((match) => ({
          id: match.path,
          to: pointAddress(props.repo, at, match.path),
          content: <Path match={match} />,
        }))
      : [];
  };
  const title = () => {
    const at = point();
    return at ? t.titleAt({ point: pointName(at) }) : repository.goToFile;
  };

  return (
    <Dialog title={title()} kind="top" onClose={() => props.onClose()}>
      <Picker
        label={title()}
        placeholder={t.placeholder}
        text={text()}
        onText={setText}
        groups={[
          {
            name: files()?.complete === false ? t.isCut : '',
            choices: choices(),
          },
        ]}
        busy={!files() && !error()}
        failed={{ wrong: error, again }}
        none={<p>{t.none}</p>}
        onPick={(picked) => {
          props.onClose();
          if (picked.to) navigate(picked.to);
        }}
      />
    </Dialog>
  );
}

/** The name first, because that is what one looks for, then where it is. */
function Path(props: { match: Match }) {
  const name = () => props.match.path.lastIndexOf('/') + 1;
  return (
    <>
      <Icon name="file" />
      <span class="picker-words">
        <Marked text={props.match.path.slice(name())} from={name()} at={props.match.at} />
      </span>
      <span class="picker-more">
        <Marked
          text={props.match.path.slice(0, Math.max(0, name() - 1))}
          from={0}
          at={props.match.at}
        />
      </span>
    </>
  );
}

/** Text with some of its characters marked. Neighbours share one mark. */
function Marked(props: { text: string; from: number; at: number[] }) {
  const parts = () => {
    const hits = new Set(props.at);
    const list: { text: string; hit: boolean }[] = [];
    for (let at = 0; at < props.text.length; at += 1) {
      const hit = hits.has(props.from + at);
      const last = list.at(-1);
      if (last?.hit === hit) last.text += props.text[at];
      else list.push({ text: props.text[at] ?? '', hit });
    }
    return list;
  };
  return (
    <For each={parts()}>{(part) => (part.hit ? <b class="hit">{part.text}</b> : part.text)}</For>
  );
}
