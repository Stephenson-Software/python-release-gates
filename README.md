# python-release-gates

Reusable GitHub Actions workflows that check whether a commit of a Python library is fit to
become a stable release. Each gate runs one kind of check against the candidate commit and
stops at the first assertion that fails. The run log and a `result.json` artifact are the
evidence. The policy that decides what to do with that evidence lives elsewhere.

These workflows publish nothing and hold no secrets. Their token is read-only.

![Two terminal windows: the tests gate on tak prints five green PASS lines and exits 0; run again expecting 0.6.0 it prints PASS checkout, FAIL version and exits 1](docs/screenshots/tests-gate-pass-fail.png)

*The tests gate run locally against tak 0.5.0: every assertion passes, then the same commit stops at `version` when 0.6.0 is expected. See [Screenshots](#screenshots).*

The first library covered is [tak](https://github.com/Stephenson-Software/tak), the
text-adventure kit that FishE, Tidewater and Overwinter are built on. From `v2` the
save-compatibility gate also covers applications that are run from a checkout rather than
installed with pip. The first is [roam](https://github.com/Preponderous-Software/roam).

## Screenshots

Every image here is real output, captured by running the gate scripts locally the way the
workflows run them (see [Run a gate locally](#run-a-gate-locally)), against
[tak](https://github.com/Stephenson-Software/tak) at `v0.5.0`
(`2bb6938ed2a1aed644f3e96163adc489e067eb10`).

**Pass and fail.** With `EXPECTED_VERSION=0.5.0` every assertion passes and the script exits 0
(the PASS/FAIL lines are filtered out of the full log with `grep`). With
`EXPECTED_VERSION=0.6.0` the gate stops at the first failing assertion, `version`, and exits 1;
that run is shown whole. Both are in the image at the top of this page.

**Run summary.** What [`gates/summarize.py`](gates/summarize.py) printed for those two runs'
`result.json`, the Markdown each workflow appends to `$GITHUB_STEP_SUMMARY`, rendered locally.

![Two run-summary tables: Tests gate PASSED with five ticked assertions, and Tests gate FAILED with checkout ticked and version crossed](docs/screenshots/run-summary.png)

**Save compatibility.** The save-compatibility gate with `scenarios/tak_slots.py`: tak `v0.2.0`
writes the saves, and tak `v0.5.0` reads them twice, appends a save and reads again, with every
baseline file left byte-identical. The PASS/FAIL lines are cut at 112 characters, since
`baseline-read` quotes the whole save view.

![A terminal: the save-compatibility gate on tak exits 0 and its eleven assertions, from baseline-install to read-3, all print PASS](docs/screenshots/save-compat-tak-pass.png)

### Run a gate locally

Each gate is a plain script driven by environment variables. The tests gate expects the
candidate checked out at `$WORK/src`, as the workflow does:

```
git clone https://github.com/Stephenson-Software/tak /tmp/prg-work/src
git -C /tmp/prg-work/src checkout 2bb6938ed2a1aed644f3e96163adc489e067eb10
REPOSITORY=Stephenson-Software/tak SHA=2bb6938ed2a1aed644f3e96163adc489e067eb10 \
    PACKAGE=tak EXPECTED_VERSION=0.5.0 PYTHON_VERSIONS=3.12 WORK=/tmp/prg-work \
    python3.12 gates/tests_gate.py
python3.12 gates/summarize.py /tmp/prg-work/result.json "Tests gate"
```

**Regenerating screenshots.** The captured output is kept in
[`docs/screenshots/src/`](docs/screenshots/src); `python3 docs/screenshots/render.py` turns it
into pages and `darkroom shoot docs/screenshots/media.json` (with
[darkroom](https://github.com/Preponderous-Software/darkroom)) captures them.

## Gates

| Workflow | Checks | Artifact |
|---|---|---|
| [`tests.yml`](.github/workflows/tests.yml) | The library's own test suite passes at the candidate commit on every supported interpreter, with the package installed as a consumer installs it, and the declared version is the one expected | `tests-<run id>` |
| [`consumers.yml`](.github/workflows/consumers.yml) | Every project that pins the library still passes its own test suite once the candidate replaces its current pin. The consumer's current pin is run first as a control, so a consumer that is already failing is reported as pre-existing rather than blamed on the candidate | `consumers-<run id>` |
| [`save-compat.yml`](.github/workflows/save-compat.yml) | Saves written by the baseline release are read by the candidate and produce the same view twice. Every file stays byte-identical, and a new save can be added beside the old ones without touching them | `save-compat-<run id>` |

Each workflow can be called two ways with the same inputs: `workflow_dispatch` (dispatched by
hand or by automation) and `workflow_call` (reused from a library's own workflow). The job is
named `<repository> @ <sha>` so a dispatched run can be found again.

## result.json

```json
{"gate": "tests", "repository": "owner/repo", "sha": "<candidate>", "candidateSha": "<candidate>",
 "complete": true, "passed": true,
 "assertions": [{"name": "tests-3.12", "passed": true, "detail": "259 passed in 4.1s"}]}
```

The file is rewritten after every assertion. `complete` turns true only when the gate finishes,
whether it passes, stops at a failing assertion or crashes. `passed` is never true while
`complete` is false, so a run that is cancelled, times out or is killed part-way leaves a
`result.json` with `"complete": false, "passed": false` and the assertions recorded up to that
point. The run summary reports such a run as `DID NOT FINISH`. `complete` arrived in `v6`
(see [Tags](#tags)), so a run from `v5` or earlier has no such key, and a killed run can leave
`"passed": true`.

`candidateSha` is the commit the gate verified. The tests gate checks it against the checkout's
`HEAD`. The consumers gate and the save-compatibility gate in `pip` mode check it against the
commit pip recorded for the installed copy (PEP 610). The save-compatibility gate in
`checkout` mode checks it against the candidate checkout's `HEAD`. An assertion named
`harness` or `control` means the check could not be run at all. It is never a verdict on the
candidate.

Each gate adds its own keys beside these, set as far as the run got:

| Gate | Keys |
|---|---|
| tests | `package`, `pythonVersions`, `version` (what pyproject.toml declares), `tests` (`{<py>: {exit, summary}}`) |
| consumers | `distribution`, `pythonVersion`, `consumers` (one entry per consumer: `repository`, `name`, `sha`, `pin`, `pinnedIn`, `pre_existing`, `skipped`, `control`, `candidate`), `preExisting` (names) |
| save-compat | `baselineRef`, `baselineSha`, `scenario`, `pythonVersion`, `installMode`, `files`, `baselineView`, `candidateView`, `migrated`, `fixture` (`{url, manifestUrl, manifest, files}`, only with a fixture) |

## Time limits and retries

| Limit | Where | What happens when it is reached |
|---|---|---|
| 1800 s per step | every `git`, `pip`, `venv` and scenario command a gate runs | the step is stopped and reported as exit 124, `timed out after 1800s`, which fails the assertion the step belongs to |
| 3600 s per test suite | the tests gate's `test_command`, and each consumers-gate suite run | the same, with `timed out after 3600s`. A consumer whose suite times out on its current pin counts as red there, so it is reported as pre-existing |
| 60 s | the save-compatibility gate's `fixture_manifest_url` download | the download fails, so the gate fails as `fixture`. The fixture archive itself has no timeout of its own |
| one retry | every `pip install` of a candidate, a baseline or a consumer's requirements | a failed install, including one that timed out, is run once more before its assertion fails. Nothing else is retried |
| 60 / 90 / 30 min per job | `tests.yml` / `consumers.yml` / `save-compat.yml` (`timeout-minutes`) | GitHub cancels the job. The summary and artifact steps still run. `result.json` holds only the assertions recorded before the cancellation, with no failing one for the step that was cut off, and reads `"complete": false, "passed": false` |

## Tests gate

| Input | Default | Meaning |
|---|---|---|
| `repository`, `sha` | — | the candidate |
| `package` | `""` | import name; when set, the package must import from `site-packages` and its `__version__` (if any) must equal `expected_version` |
| `python_versions` | `3.12` | comma-separated interpreters |
| `install_extras` | `dev` | extras installed with the package |
| `test_command` | `python -m pytest -q` | run in the checkout; a leading `python` or `python3` is the gate's virtualenv |
| `expected_version` | `""` | the `[project] version` pyproject.toml must declare. When pyproject.toml's version is dynamic (`dynamic = ["version"]`, read from the package at build time; `v7`), `package` must be set and its installed `__version__` must equal this on every interpreter |

Assertions: `checkout`, `version` (only when `expected_version` is set), then for each
interpreter `install-<py>`, `import-<py>` (only when `package` is set), `tests-<py>`.

## Consumers gate

| Input | Default | Meaning |
|---|---|---|
| `repository`, `sha` | — | the candidate |
| `consumers` | — | one per line (or comma-separated): `owner/repo [extra pip package …]`, e.g. `Stephenson-Software/FishE pygame` |
| `distribution` | repository name | the name the consumers' `requirements.txt` uses |
| `python_version` | `3.12` | interpreter for every consumer |
| `test_command` | `python -m pytest -q` | run in each consumer's checkout; a leading `python` or `python3` is that consumer's virtualenv |
| `pin_sources` | `requirements` | where a consumer's pin is looked for: `requirements` = `requirements.txt` only; `all` (v3) = `requirements.txt`, then any other `requirements*.txt`, then `pyproject.toml` `[project]` dependencies and optional-dependencies |

For each consumer, its default branch is cloned and installed the way its pin is: its own
`requirements.txt`; with `pin_sources: all`, also the side requirements file that carries the
pin (`requirements-record.txt`, say), or the consumer itself (`pip install -e .[extra]`) when
the pin is a `pyproject.toml` dependency or extra.
Its suite is then run twice: once on the pin it carries today (`control-<Name>`) and once
with the candidate installed over it (`install-<Name>`, `candidate-<Name>`). A consumer whose
requirements do not name the library is skipped (`pin-<Name>` says so). A requirement names
the library by its distribution name or by the whole repository URL, so
`owner/tak-client` is not a pin of `owner/tak`. An empty consumer
list, a consumer that cannot be cloned, or one whose own requirements do not install fails as
`control`: the check could not run. An unknown `pin_sources` fails as `harness`. A run in which
every consumer is skipped has tested nothing and still passes.

Assertions, for each consumer: `pin-<Name>` (passes whether the pin was found or the consumer is
skipped), `control-<Name>` (always passes; its detail says whether the suite was green, and a red
suite marks the consumer pre-existing), `install-<Name>`, `candidate-<Name>` (passes for a
pre-existing consumer whatever the suite does). `control` and `harness` are recorded only when
they fail. `pytest`, `pytest-cov` and the consumer's extra pip packages are installed with it.

## Save-compatibility gate

| Input | Default | Meaning |
|---|---|---|
| `repository`, `sha` | — | the candidate |
| `baseline_ref` | — | the release the saves are written with (a tag) |
| `scenario` | — | a script in [`scenarios/`](scenarios) that drives the library's save API: `write DIR`, `read DIR` (one line holding a JSON object; the last such line in the output is the view, so a warning around it is ignored), `append DIR` |
| `distribution` | repository name | pip distribution name |
| `python_version` | `3.12` | interpreter for both versions |
| `fixture_url` | `""` | optional curated saves (a `.tar.gz` of a save directory) read by both versions |
| `fixture_manifest_url` | `""` | optional `manifest.json` describing the fixture |
| `install_mode` | `pip` | `pip`: each version is installed from git as a distribution. `checkout` (v2): each version is a git checkout with its own `requirements.txt` installed, and the scenario runs from that checkout with `<checkout>/<source_root>` on `PYTHONPATH`, `APP_SOURCE` set to the checkout, and SDL's dummy drivers |
| `source_root` | `src` | checkout mode: the directory put on `PYTHONPATH` |

Assertions: `baseline-install`, `candidate-install`, `baseline-write`, `baseline-read`,
`read-1`, `files-kept-1`, `read-2`, `files-kept-2`, `append`, `files-kept-3`, `read-3`.
With a fixture the gate also checks `fixture`, `fixture-baseline`, `fixture-expected` (only
when the manifest gives `expected` counts), `fixture-read-1`, `fixture-files-kept-1`,
`fixture-read-2` and `fixture-files-kept-2`.
A failure in any of them means saves may not survive the upgrade. A fixture that was asked
for but cannot be downloaded or unpacked fails the gate. It is never skipped. A baseline
write or a fixture archive that leaves only directories, with no file in them, fails as
`baseline-write` or `fixture`: an empty directory is not a save. A manifest
given without a fixture fails as `fixture`. A scenario that is not a file in this repository
or an unknown `install_mode` fails as `harness`. The artifact also holds the `saves/`
directory the baseline wrote and the candidate appended to.

A fixture manifest has the same shape as the
[plugin-fixtures](https://github.com/Dans-Plugins/plugin-fixtures) manifest, with the counts
taken from the save view:

```json
{"library": "tak", "slug": "tak", "version": "0.2.0", "scenario": "scenarios/tak_slots.py",
 "recordedAt": "2026-09-26T00:00:00Z", "primaryFile": "save.json",
 "expected": {"saves": 5, "unreadable": 3, "valid": 1, "next_slot": 3}}
```

`expected` may hold any of those four counts, and each one given must equal what the baseline's
view reports. `primaryFile`, when given, is passed to the scenario as `TAK_PRIMARY_FILE`.

[`scenarios/tak_slots.py`](scenarios/tak_slots.py) covers tak's save **slot** layer:
numbered slot directories, the listing and metadata the save menu shows, damaged and empty
primary files (listed, unpickable, never reused), directories that are not slots, the next
free slot, and JSON Schema validation. Each game owns the format of the files inside a slot,
so that format is covered by the games' own test suites, which the consumers gate runs.

[`scenarios/roam_saves.py`](scenarios/roam_saves.py) (checkout mode) covers roam's worlds.
Worlds are written through the baseline's own world and save code. Each version's view of a world is
what that version reconstructs from the files: the listing, the player, the inventory, every
room's entities, and whether every file validates against that version's own schemas. roam
treats an unreadable file as absent instead of failing, so a load that quietly fell back to
defaults shows up as a changed view.

[`scenarios/trace_client_install_id.py`](scenarios/trace_client_install_id.py) covers
trace-client-python's one piece of state, the installation-ID file (`install_id_file=`,
`TraceClient.install_id_from_file`): a file the client created, hand-written IDs it accepts
(whitespace, CRLF, blank or non-ID lines before the ID, 255 characters), files with no ID line
that it replaces with a fresh uuid4 (empty, too long, bad or non-ASCII characters, a BOM), and
entries it cannot read and must leave alone (not UTF-8, a directory). A file the loader would
replace is loaded from a temporary copy, so reading leaves the directory as it was; every other
entry is loaded in place and also handed to a disabled client, which must load and write
nothing. Nothing is sent over the network. Dispatch with `distribution=trace-client` and a bare
baseline tag such as `0.4.1`.

[`scenarios/gardener_state.py`](scenarios/gardener_state.py) covers gardener's state
directory, one per device: the SQLite run history, the garden list, the merge allow-list,
the overnight cursor, `notify.env` and `hub.env`, and a hub store with two devices' pushed
runs, their lists and a heartbeat. Everything is written and read through gardener's own
functions, with every clock the readers take pinned. Any write changes a SQLite file's
bytes, so `append` copies one device's directory and records a run in the copy through the
candidate's writer path. That write runs the candidate's migrations on the baseline's file,
and the scenario fails unless every earlier run still reads the same afterwards.
A run is reported with every field gardener v0.5.0's `Run` had, null or not, and a field
added since only when it holds a value, so a column a newer release adds with no value for
older runs (such as `provider` or a token count) is not taken for a changed save. An added field
that reads back with a value for an old run, and any changed or missing earlier field, still
fails. Per-day totals, like the other aggregates, are compared on the fields the baseline had.

[`scenarios/usd_recorder_recordings.py`](scenarios/usd_recorder_recordings.py) covers
usd-recorder's recordings. The baseline writes them through the library's public API:
`Recorder` stages (unchunked `.usda` and binary `.usdc`, chunked into value clips and
flattened, published live by checkpoints) and `usd-replay/1` replays. Between them they use
every typed value, event channels, entities that arrive late, leave and come back, and every
optional part of the replay contract. Each version's view of a recording is what its own
readers report: `inspect_stage`, `has_clips`, every attribute and computed visibility resolved
at every tick for a stage, and `validate_replay`, `replay_info` and `read_replay` for a
replay.

[`scenarios/darkroom_state.py`](scenarios/darkroom_state.py) covers darkroom's per-project
state: `.darkroom/state.json` and the takes under `.darkroom/takes/`, beside a shot list. The
baseline shoots two projects with the `command` backend and a standard-library stand-in for a
capture program (stills, a clip with GIF, poster and contact sheet, a still under two tags, a
prep and the still that depends on it, and a shot recorded by `shoot --adopt`). darkroom
promises that upgrading does not by itself make a shot stale, so each version's view of a
project is what its own `shoot` does to it: every shot `kept` (state entry, take and outputs
byte-identical) or `rewritten`, plus whether the recorded hashes equal that version's own and
the outputs it expects. darkroom's capture hash includes the project's absolute path, so that
shoot runs in place and the project is restored byte for byte from a copy afterwards.

### Game scenarios (checkout mode)

Four scenarios cover games that are run from a checkout. Each one **plays** the baseline: the
game's own code runs its own menus or game loop, and every byte of every save is written by the
game's own save code. Nothing is hand-written. A seeded bot,
[`scenarios/menu_bot.py`](scenarios/menu_bot.py), stands in for the front-end of the menu-driven
games. At every menu it picks an option the game offers and does not refuse, and it never quits,
retires or deletes. Each written save directory carries a `provenance.json` that records the
commit, version, Python and sessions played. A version's view of a save is what it reconstructs:
the save is loaded by the version's own loader (any migration runs there) and written back by its
own writer into a scratch place. The result is projected onto the keys of the file on disk, so a
key the version drops shows as `"<dropped>"` and a key it adds is not held against it. Reads work
on a copy, so they never touch the saves.

| Scenario | Game | Saves | Run with |
|---|---|---|---|
| [`tak_game_saves.py`](scenarios/tak_game_saves.py) | the tak text adventures with one `save.json` per tak slot: [Tidewater](https://github.com/Stephenson-Software/Tidewater), [Overwinter](https://github.com/Stephenson-Software/Overwinter), [Night Ferry](https://github.com/Stephenson-Software/Night-Ferry) | `slot_N/save.json`, found through the game's own `SaveFileManager`; reconstructed by the game's own `load()` and `save()` (which also validates it against the reading version's `schemas/save.json`) | `source_root=src` |
| [`fishe_saves.py`](scenarios/fishe_saves.py) | [FishE](https://github.com/Stephenson-Software/FishE) | `player.json`, `stats.json`, `timeService.json`, either flat in the data directory (2.x) or in `slot_N/` (since FishE moved onto tak); a slots version first moves a flat save into a slot, as it does at launch | `source_root=src`; also reads the `tak/fishe-2026-07-04` fixture; a flat baseline needs `v5` or later (see `SAVE_MIGRATIONS` below) |
| [`cave_saves.py`](scenarios/cave_saves.py) | [Cave](https://github.com/Stephenson-Software/Cave-Console-Game) | one `savefile.txt` per installation, written by the game answered on stdin; the view is where the game resumes | `source_root=.` |
| [`ophidian_saves.py`](scenarios/ophidian_saves.py) | [ophidian](https://github.com/Preponderous-Software/ophidian) | one `save.json` per installation (progress across runs and an obituary per run), written while the bot plays the text-UI game loop; a version from before `src/progression/save.py` keeps no saves | `source_root=src` |

A slots-era FishE reading a flat 2.x save moves it into a slot when it launches, and the `append`
step launches the candidate. `fishe_saves.py` therefore declares that one move:

```python
SAVE_MIGRATIONS = {"player.json": "slot_1/player.json", "stats.json": "slot_1/stats.json",
                   "timeService.json": "slot_1/timeService.json"}
```

From `v5`, a scenario may declare `SAVE_MIGRATIONS = {old path: new path}` (relative to the save
directory) at its top level. The gate reads it statically and never runs it. In `files-kept-3`, a declared
file may be gone from its old path only when its new path did not exist before and now holds
exactly the same bytes. Every move is listed in the assertion's detail and in `result.json` under
`migrated`. Any other removal, any changed byte, and a declared file that arrives changed or does
not arrive all still fail. `read-3` still requires every baseline save to read back exactly as the
baseline did. A malformed declaration fails as `harness`.

## Dispatch by hand

```
gh workflow run save-compat.yml --repo Stephenson-Software/python-release-gates --ref v1 \
  -f repository=Stephenson-Software/tak -f sha=<commit> \
  -f baseline_ref=v0.2.0 -f scenario=scenarios/tak_slots.py -f distribution=tak
```

```
gh workflow run save-compat.yml --repo Stephenson-Software/python-release-gates --ref v2 \
  -f repository=Preponderous-Software/roam -f sha=<commit> -f baseline_ref=0.12.0 \
  -f scenario=scenarios/roam_saves.py -f install_mode=checkout
```

```
gh workflow run save-compat.yml --repo Stephenson-Software/python-release-gates --ref v5 \
  -f repository=Stephenson-Software/gardener -f sha=<commit> -f baseline_ref=v0.4.7 \
  -f scenario=scenarios/gardener_state.py -f distribution=gardener
```

```
gh workflow run save-compat.yml --repo Stephenson-Software/python-release-gates --ref v5 \
  -f repository=Preponderous-Software/usd-recorder -f sha=<commit> -f baseline_ref=v0.2.0 \
  -f scenario=scenarios/usd_recorder_recordings.py -f distribution=usd-recorder
```

```
gh workflow run save-compat.yml --repo Stephenson-Software/python-release-gates --ref v7 \
  -f repository=Preponderous-Software/darkroom -f sha=<commit> -f baseline_ref=v0.7.1 \
  -f scenario=scenarios/darkroom_state.py -f distribution=darkroom
```

Reference a tag, never a branch, so that a change here cannot alter a check already in
progress.

## Tags

The gate that runs is the one in the tag given to `--ref` or to `uses:`, with that tag's
scenarios. A scenario or an input the tag does not hold cannot be used: a scenario missing from
it fails as `harness`. Each tag holds everything in the tags before it.

| Tag | Adds |
|---|---|
| `v1` | the three gates, optional fixtures, `tak_slots.py` |
| `v2` | `install_mode`, `source_root`, `fidelity` blocks, `roam_saves.py` |
| `v3` | `pin_sources`, `gardener_state.py`, `trace_client_install_id.py`, `usd_recorder_recordings.py` |
| `v4` | `tak_game_saves.py`, `fishe_saves.py`, `cave_saves.py`, `ophidian_saves.py`, `menu_bot.py`; an unknown `pin_sources` fails as `harness` with a `result.json` (before, the gate exited with none) |
| `v5` | `SAVE_MIGRATIONS`, declared by `fishe_saves.py` |
| `v6` | `complete` in `result.json` and the summary's `DID NOT FINISH`; a package without `__version__` passes `import-<py>` (in `v5` and earlier it fails); stderr after a scenario's JSON line no longer fails the read (in `v5` and earlier it does); a view must be a JSON object (in `v5` and earlier any JSON on the last line is taken as the view); a URL pin must name the repository whole, so `owner/tak-client` no longer pins `owner/tak` (in `v5` and earlier the consumer is tested, not skipped); a baseline write or fixture that leaves only directories fails `baseline-write` or `fixture` (in `v5` and earlier it passes with `0 file(s)`); an indented `version` key, or a comment after the `[project]` header, is read by the `version` check (in `v5` and earlier it reads as none, so `version` fails); the gate jobs run on `ubuntu-24.04`, where Python 3.8 and 3.9 can be set up (in `v5` and earlier they run on `ubuntu-latest`, which no longer has them) |
| `v7` | `darkroom_state.py`; a dynamic version (`dynamic = ["version"]` in pyproject.toml) is checked through the installed package's `__version__`, which every `import-<py>` must report as `expected_version` (in `v6` and earlier `version` fails, since pyproject.toml declares none) |
| `v8` | `gardener_state.py` accepts null-valued fields a newer version adds to old runs; `roam_saves.py` gives the explorer the oak, stone or apples that the version's generated rooms did not hold (in `v7` and earlier `baseline-write` fails for Roam 0.13.0) |

## License

MIT — see [LICENSE](LICENSE).

---

_drafted by Claude on behalf of Daniel Stephenson_
