import type { Trunk } from '../../api/shapes-history';

/**
 * Which lane of the graph each commit is in, and what runs between two rows. It goes from the
 * newest commit down and needs only what is above, so more commits can be added below at any time
 * and nothing that was placed moves. A lane is a column, 0 at the left; a vessel is a branch that
 * runs in one. The default branch has lane 0 for itself.
 */

/** Beyond this lane nothing is drawn apart: those are counted together. */
export const MOST_LANES = 8;

export interface Vessel {
  /** How many commits it carries, as far as they are known. The width comes from it. */
  count: number;
  isTrunk: boolean;
}

/** A piece of a vessel, from one row to the next. */
export interface Strand {
  vessel: Vessel;
  /** The lane that it belongs to. It can begin or end in another one, at a commit. */
  lane: number;
  from: number;
  to: number;
  /** Runs into a vessel that is there already: a merge of something that others wait for too. */
  joins?: boolean;
}

export interface Placed {
  lane: number;
  vessel: Vessel;
  isMerge: boolean;
  /** The trunk goes on above this row, with commits that are not in the list. */
  isCutAbove: boolean;
  /** Between this row and the next. */
  strands: Strand[];
  /** How many lanes from `MOST_LANES` on are in use below this row. */
  beyond: number;
}

interface Waiting {
  /** The commit that comes next in this lane. */
  id: string;
  vessel: Vessel;
}

export class Lanes {
  readonly rows: Placed[] = [];
  private readonly open: (Waiting | null)[] = [];
  private readonly first: number;
  private readonly trunk: Vessel = { count: 0, isTrunk: true };

  constructor(private readonly main: Trunk | null) {
    this.first = main ? 1 : 0;
  }

  /** The lanes that are in use, of those that are drawn. */
  get width(): number {
    let most = this.first;
    for (const row of this.rows) {
      if (row.beyond > 0) return MOST_LANES;
      for (const { lane } of [row, ...row.strands]) if (lane + 1 > most) most = lane + 1;
    }
    return Math.min(MOST_LANES, most);
  }

  add(commits: readonly { id: string; parents?: string[] }[]) {
    for (const { id, parents } of commits) this.place(id, parents ?? []);
  }

  private free(): number {
    for (let lane = this.first; lane < this.open.length; lane += 1)
      if (!this.open[lane]) return lane;
    return Math.max(this.first, this.open.length);
  }

  private place(id: string, parents: string[]) {
    const { open } = this;
    const isEntry = this.main?.entry === id;
    let lane = isEntry ? 0 : open.findIndex((waiting) => waiting?.id === id);
    if (lane < 0) lane = this.free();
    const vessel = isEntry ? this.trunk : (open[lane]?.vessel ?? { count: 0, isTrunk: false });
    vessel.count += 1;

    // Whoever waits for this commit comes to its lane.
    const above = this.rows.at(-1);
    open.forEach((waiting, from) => {
      if (waiting?.id !== id) return;
      if (from !== lane && above) {
        if (from >= MOST_LANES && lane < MOST_LANES)
          above.strands.push({ vessel: waiting.vessel, lane: from, from, to: lane });
        for (const strand of above.strands) if (strand.lane === from) strand.to = lane;
      }
      open[from] = null;
    });

    const strands: Strand[] = [];
    const [first, ...others] = parents;
    if (first) open[lane] = { id: first, vessel };
    for (const id of others) {
      const isMain = this.main?.entry === id;
      let to = isMain ? 0 : open.findIndex((waiting) => waiting?.id === id);
      const joins = to >= 0 && Boolean(open[to]);
      if (to < 0) to = this.free();
      const waiting = open[to] ?? {
        id,
        vessel: isMain ? this.trunk : { count: 0, isTrunk: false },
      };
      open[to] = waiting;
      if (lane < MOST_LANES || to < MOST_LANES)
        strands.push({ vessel: waiting.vessel, lane: to, from: lane, to, joins });
    }
    let beyond = 0;
    open.forEach((waiting, at) => {
      if (!waiting) return;
      if (at >= MOST_LANES) beyond += 1;
      else if (!strands.some((strand) => strand.lane === at && !strand.joins))
        strands.push({ vessel: waiting.vessel, lane: at, from: at, to: at });
    });
    while (open.length > 0 && !open.at(-1)) open.pop();
    this.rows.push({
      lane,
      vessel,
      isMerge: parents.length > 1,
      isCutAbove: isEntry && !this.main?.is_tip,
      strands,
      beyond,
    });
  }
}

/** How wide a vessel is, in pixels: by the commits it carries, on a logarithmic scale. */
export const thickness = (vessel: Vessel) =>
  vessel.isTrunk ? 17 : Math.min(13, 9 + 0.9 * Math.log2(Math.max(1, vessel.count)));
