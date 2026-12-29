import type { Repo } from '../../api/shapes';
import type { HomeAnswer } from '../../api/shapes-source';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import * as t from '#texts/source';
import { releaseAddress } from '../releases/addresses';
import './latest-release.css';

/** The way to the latest release. Loaded only for repositories that have one. */
export default function LatestRelease(props: {
  repo: Repo;
  release: NonNullable<HomeAnswer['release']>;
}) {
  return (
    <a class="about-release" href={releaseAddress(props.repo, props.release.tag)}>
      <Icon name="tag" />
      <span>
        {t.latestRelease({
          name: () => <bdi>{props.release.name}</bdi>,
          time: () => <Time at={props.release.at} />,
        })}
      </span>
    </a>
  );
}
