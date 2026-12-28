# Measuring Blood Source

On Linux x86-64 or arm64 with four CPUs, the build tools, rootless Podman, zlib headers and Chrome (`CHROME`), run `bench/update`. For `agents`, first install `bench/requirements.txt` in a Python virtual environment. The command builds the release and runs the standard parts of [bench/run](run) on this machine. Hardware counters are optional (`--parts cycles`).

Try `bench/update --quick --parts push` or select several parts with `--parts pages,clone`. Read `build/bench/latest-<arch>-all.json` for medians, units, changes and publication lines. A selection has its own file, trials use `trial-`, and raw visits sit beside it. Change is the median minus the previous median for that selection. It is null if the machine differs or a value has no baseline. The first run compares against the latest published set.

Only a complete non-trial run from a clean checkout with a matching machine and no noisy headline values gets `publishable: true`. Review both architectures and the prose before copying their full raw files into a new dated directory as `<name>-amd64.json` and `<name>-arm64.json`. The `local_release` field puts these runs in the architecture columns. [bench/tables](tables) reads the newest published directory in `bench/results/`. Then `node design/readme/chart.mjs` draws the README image. A local run leaves the published numbers alone.
