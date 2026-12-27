import { For } from 'solid-js';
import type { Point, Repo } from '../../api/shapes';
import { placeAddress, pointAddress, type View } from '../../app/addresses';
import { Heading } from '../../app/Page';

/**
 * The path of a page as links to the directories above it. It is the heading of the page, which
 * then says `<Page title={path} heading="own">`.
 */
export function Crumbs(props: {
  repo: Repo;
  point: Point;
  path: string;
  /** Only when the path is not UTF-8: how the server writes it in an address. */
  link?: string;
  view?: View;
}) {
  const parts = () => {
    const names = props.path.split('/').filter(Boolean);
    const links = props.link?.split('/');
    return names.map((name, at) => ({
      name,
      path: names.slice(0, at + 1).join('/'),
      link: links?.slice(0, at + 1).join('/'),
    }));
  };
  return (
    <Heading class="crumbs">
      <a href={pointAddress(props.repo, props.point, '', props.view)}>{props.repo.name}</a>
      <For each={parts()}>
        {(part, at) => (
          <>
            <span class="crumb-slash">/</span>
            {at() === parts().length - 1 ? (
              <span class="crumb-last">{part.name}</span>
            ) : (
              <a href={placeAddress(props.repo, props.point, part, props.view)}>{part.name}</a>
            )}
          </>
        )}
      </For>
    </Heading>
  );
}
