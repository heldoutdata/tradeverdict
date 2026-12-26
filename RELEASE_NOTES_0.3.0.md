Two records that make selective reporting harder, written for people who test many strategy variants.

- Held-back data register. `tradeverdict data declare NAME --max-opens 1` declares an out-of-sample slice. Every `costs --holdout NAME` run, or `data open NAME`, appends the time, a note and the file's SHA-256 to `tradeverdict_data.jsonl`. Past the limit the output says the result can no longer count as out-of-sample. A limit cannot be raised after the fact, and a changed file is flagged.
- Run log. `costs --log-runs FOLDER` writes every run, pass or fail, as a numbered JSON file that is never overwritten. Each record holds the hash of the previous one. `runs list` shows the verdict counts and `runs verify` reports deleted or edited runs. Deleting only the newest run is not detectable from the chain alone; keep the folder in git.
- `costs` now exits with code 1 only on FAIL, as before, and records "NO BAR" when no `--min-pf` is given.

Python 3.10 or newer. 67 tests.
