import { For } from 'solid-js';
import type { Piece } from '../api/shapes-history';

/** A text of which some stretches lead to another site. */
export function Pieces(props: { of: Piece[] }) {
  return (
    <For each={props.of}>
      {(piece) =>
        piece.href ? (
          <a href={piece.href} rel="nofollow noopener noreferrer external">
            {piece.text}
          </a>
        ) : (
          piece.text
        )
      }
    </For>
  );
}
