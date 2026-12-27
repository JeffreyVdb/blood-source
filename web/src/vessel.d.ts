/** The shapes of ui/vessel.js, which the drawings of the design use too. */
declare module '*/ui/vessel.js' {
  export function rng(seed: number): () => number;
  export function lump(
    x: number,
    y: number,
    radius: number,
    random: () => number,
    options?: { n?: number; rough?: number },
  ): string;
}
