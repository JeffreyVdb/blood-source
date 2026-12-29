import type { Rolldown } from 'vite';

/** The chunks of some modules and of the entry, with everything that they import. */
export function withImports(
  bundle: Rolldown.OutputBundle,
  modules: string[],
  fail: (message: string) => never,
): Rolldown.OutputChunk[] {
  const chunks = Object.values(bundle).filter((file) => file.type === 'chunk');
  const found = new Set(chunks.filter((chunk) => chunk.isEntry));
  for (const module of modules) {
    const own = chunks.find(
      (chunk) =>
        chunk.facadeModuleId?.endsWith(module) || chunk.moduleIds.some((id) => id.endsWith(module)),
    );
    if (!own) fail(`No chunk of its own for ${module}. Update vite.config.ts.`);
    found.add(own);
  }
  for (const chunk of found) {
    for (const other of chunks) if (chunk.imports.includes(other.fileName)) found.add(other);
  }
  return [...found];
}
