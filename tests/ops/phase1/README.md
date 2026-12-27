# A database of phase 1

`blood-source.db` and `installation` were made by the program of phase 1, so that tests can update it as a real server would. It knew version 1 of the schema and nothing later.

They come from the program built from commit `87b7a91` (phase 1, on `main`), on 2026-12-27:

```sh
git worktree add --detach /tmp/phase1 87b7a91
cd /tmp/phase1 && scripts/setup && scripts/build --release
build/linux-x64/blood-source migrate --data /tmp/phase1-data
cp /tmp/phase1-data/blood-source.db /tmp/phase1-data/installation tests/ops/phase1/
```

Nobody ever used this installation, so its id says nothing. Never make these files again with a newer program: they are worth something only because the old one wrote them. `tests/ops/test_update.py` fills a copy of them before it updates it.

Set `BLOOD_SOURCE_PHASE1` to that program, and the test also shows that it refuses the updated database.

`backup/` is a backup of these files that the same program made, with `backup DIR --data` on a copy of them. `tests/ops/test_repositories.py` verifies and restores it, because the format has a higher number since phase 2.
