import * as t from '#texts/mirrors';
import type { Repo } from '../../api/shapes';
import { mirrorsAddress } from './place';
import './mirrors.css';

/** The way back to the list, above the page of one mirror. */
export function MirrorWay(props: { repo: Repo; words: string }) {
  return (
    <p class="crumbs mirror-way">
      <a href={mirrorsAddress(props.repo)}>{t.mirrors}</a>
      <span class="crumb-slash">/</span>
      <strong>{props.words}</strong>
    </p>
  );
}
