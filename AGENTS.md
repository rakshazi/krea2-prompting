# krea2-prompting

Agent Skills repo: Markdown that an image-prompting and rendering agent reads, plus the Python scripts it runs. `SKILL.md` loads whole on every activation; a `references/*.md` file loads only when a task opens it; `scripts/*.py` runs when the frame has to exist.

## Commands

- Full check: `python3 evals/lint.py` # body budget, reference map, section pointers, phrases quoted in two files
- Script tests: `python3 -m unittest discover -s tests` # graph wiring, mask geometry, cuts, composites; the schema checks skip themselves when no ComfyUI answers
- Regenerate the shipped graphs: `python3 scripts/render.py --write-assets assets` # after any wiring change
- Regenerate the schema fixture: `python3 scripts/snapshot_schema.py` # after a wiring change adds a node class, or when ComfyUI moves an input; `tests/fixtures/object_info.json` is what the offline schema test reads

## Conventions

- A new finding gets one home: the section of the `references/` file it belongs to, written as the rule plus the wording that worked.
- `SKILL.md` takes that finding as one row of "When the brief contains", or as one line of "Every prompt" when it applies to nearly every image. The row says what to do in plain words; the quoted wording and the receipt stay in the reference.
- A finding that refines an existing rule edits that rule in place. It gets no section of its own.
- Point at a section in this form: `references/poses.md`, "Hands and held objects". The lint resolves that form and no other.
- Mark a finding tested only when a render showed it. An untested claim says so.
- A new reference file also gets a row in the `README.md` "What's inside" table. A new script also gets a row in `references/rendering.md`, "The scripts".
- Prose is one line per paragraph: no hard wraps. A wrap at the wrong word splits an inline code span, which renders as a stray backtick, and it wrecks every `grep` and every diff over the file. Tables, fences, list items and the frontmatter keep their own line breaks.
- A command has one home: `references/rendering.md`. `SKILL.md` points at the file, never at the flags. The lint flags a quoted phrase that turns up in two files, and a command is a phrase.
- A file name, folder or download link has one home: `references/comfyui-install.md`. Other references name the file they need and point there.
- Graph wiring lives in the builder functions in `scripts/render.py` and `scripts/inpaint.py`, and `assets/*.json` is generated from them. Change the code, then regenerate; the tests compare the two and fail on drift.
- Pixel sizes live in `comfy.ANCHORS`, Krea 2's published 1K buckets, and the resolution table in `references/krea2-core.md` restates them for the reader. The default `--size` is one of those anchors, and a size that is not on the grid needs a reason before it lands in an example.

## Boundaries

- Always: `python3 evals/lint.py` and `python3 -m unittest discover -s tests` exit 0 before handoff.
- Never: leak env-specific details (host paths, instance ids, the owner's private LoRA catalogue). The public Krea 2, Lustify and heretic file names are already published in this repo; a new weight the owner trained stays out.

## Pointers

- `evals/evals.json` - what a correct answer contains, per brief. Read when a finding changes the expected answer.
- `tests/` - run them before touching a graph builder; they encode the wiring the prose promises.
