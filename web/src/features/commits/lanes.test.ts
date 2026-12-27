import { describe, expect, it } from 'vitest';
import { drawGraph, type Look } from './draw';
import { Lanes, MOST_LANES, thickness } from './lanes';

/** `c: a b` is a commit with the parents a and b. */
const read = (text: string) =>
  text
    .trim()
    .split('\n')
    .map((line) => {
      const [id = '', parents = ''] = line.trim().split(':');
      return { id, parents: parents.split(' ').filter(Boolean) };
    });
const place = (text: string, entry = '', isTip = true) => {
  const lanes = new Lanes(entry ? { name: 'main', entry, is_tip: isTip } : null);
  lanes.add(read(text));
  return lanes;
};
const lanesOf = (lanes: Lanes) => lanes.rows.map((row) => row.lane);

/** Every commit is linked to its parents by strands, whatever else runs beside it. */
function checkLinks(text: string, lanes: Lanes) {
  const commits = read(text);
  const rowOf = new Map(commits.map((commit, row) => [commit.id, row]));
  commits.forEach(({ id, parents }, row) => {
    const found = new Set<number>();
    const follow = (from: number, at: number) => {
      for (let strands = lanes.rows[from]?.strands.filter((s) => s.from === at) ?? []; ;) {
        for (const strand of strands) {
          const next = lanes.rows[from + 1];
          if (next?.lane === strand.to) found.add(from + 1);
          else if (next) follow(from + 1, strand.to);
        }
        return;
      }
    };
    follow(row, lanes.rows[row]?.lane ?? -1);
    for (const parent of parents) expect(found, `${id} to ${parent}`).toContain(rowOf.get(parent));
  });
}

describe('the lanes of a graph', () => {
  it('keeps the first lane for the default branch, also where another branch is newer', () => {
    const lanes = place('x:w\nw:c\nc:b\nb:a\na:', 'c');
    expect(lanesOf(lanes)).toEqual([1, 1, 0, 0, 0]);
    expect(lanes.rows[2]?.vessel).toMatchObject({ isTrunk: true, count: 3 });
  });

  it('lets a merged branch leave and come back', () => {
    const text = 'm:b y\ny:x\nb:a\nx:a\na:';
    const lanes = place(text, 'm');
    expect(lanesOf(lanes)).toEqual([0, 1, 0, 1, 0]);
    expect(lanes.rows[3]?.strands).toContainEqual(expect.objectContaining({ from: 1, to: 0 }));
    checkLinks(text, lanes);
  });

  it('draws octopus merges, several roots and parents in common', () => {
    for (const text of [
      'o:a b c d\nd:a\nc:a\nb:a\na:',
      'm:a r\nr:\na:',
      'm:p q\nn:p q\nq:p\np:',
      'x:a\ny:a\nz:a\na:',
    ])
      checkLinks(text, place(text));
  });

  it('gives the same result whether commits come at once or in pages', () => {
    const text = 'm:b y\nz:b\ny:x\nb:a w\nw:x\nx:a\na:';
    const paged = new Lanes({ name: 'main', entry: 'm', is_tip: true });
    for (const commit of read(text)) paged.add([commit]);
    expect(paged.rows).toEqual(place(text, 'm').rows);
  });

  it('counts what is too much to be drawn, and never loses a commit', () => {
    const tips = Array.from({ length: 40 }, (_, at) => `t${at}:a`).join('\n');
    const lanes = place(`${tips}\na:`, 'a');
    expect(lanes.width).toBe(MOST_LANES);
    expect(lanes.rows[39]?.beyond).toBe(40 + 1 - MOST_LANES);
    expect(lanes.rows).toHaveLength(41);
    expect(lanes.rows[40]).toMatchObject({ lane: 0, beyond: 0, strands: [] });
  });

  it('says where the default branch goes on above', () => {
    expect(place('x:c\nc:b\nb:', 'c', false).rows[1]?.isCutAbove).toBe(true);
    expect(place('x:c\nc:b\nb:', 'c', true).rows[1]?.isCutAbove).toBe(false);
  });

  it('makes the default branch the widest, and others wider with their commits', () => {
    const width = (count: number, isTrunk = false) => thickness({ count, isTrunk });
    expect(width(2)).toBeGreaterThan(width(1));
    expect(width(1, true)).toBeGreaterThan(width(1_000_000));
  });
});

describe('the drawing', () => {
  const draw = (text: string, lanes: number, count = 50) => {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    const look: Look = { row: 40, lane: 20, left: 10, lanes };
    const placed = place(text, 'm');
    drawGraph(svg, placed, 0, Math.min(count, placed.rows.length), look, (row) => row === 0);
    return svg;
  };

  it('has a cell for each commit, a white one for a release and a mouth for each join', () => {
    const svg = draw('m:b y\ny:b\nb:', 8);
    expect(svg.querySelectorAll('.red')).toHaveLength(2);
    expect(svg.querySelectorAll('.white')).toHaveLength(1);
    expect(svg.querySelectorAll('.lumen.flat')).toHaveLength(2);
  });

  it('puts the inner vessel over the outer one', () => {
    const walls = [...draw('m:b y\ny:b\nb:', 8).querySelectorAll('.wall')];
    expect(walls.at(-1)?.getAttribute('d')).toMatch(/^M10 /);
  });

  it('folds all but the default branch into one, with their number', () => {
    const svg = draw('m:b x y\nx:b\ny:b\nb:', 1);
    expect(svg.querySelectorAll('.wall')).toHaveLength(2);
    expect(svg.querySelector('.folded')?.textContent).toBe('+2');
  });
});
