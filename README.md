# krea2-prompting

> absolute unnecessary story about how the skill was created and why: [rakshazi.me/blog/krea2-prompting-skill/](https://rakshazi.me/blog/krea2-prompting-skill/), just in case you want to waste some time.

I can run Krea 2 Turbo on my local hardware now, so I did the obvious thing: spent a stupid amount of time generating images and writing down what actually happened.

I ran it locally because paying a cloud provider by the hour to find out whether one adjective changes the anatomy is a bad business model.

This repo is the result. It is an agent skill for Krea 2 Turbo in ComfyUI: prompts, settings, pose blocks, style names, and a pile of "this wording works, this wording produces tasteful garbage" notes. It also installs ComfyUI, fetches the models, and renders the frame, so one ask can go from an empty machine to a finished image.

Prompting, ComfyUI setup and rendering. No models, no weights, no checkpoint shipped; the install guide links the public files and the scripts talk to your own server.

To be clear: my day job is Go backend development. I don't have a Hugo Award in Prompt Engineering, and I'm not trying to win one. I just want the image to match the prompt.

## The take

Krea 2's text encoder is Qwen3-VL, so it reads sentences like a language model. Most prompt guides still hand you `masterpiece, best quality, 8k, ultra detailed`, then act surprised when the output looks like a stock photo from 2023.

This skill goes the other way: write what the camera sees, name the light, name the material, and stop stacking adjectives.

## About the AI thing

Yes, an AI wrote most of this. No, that doesn't make it another confident pile of prompt folklore. Fair question, though.

**Every "tested" claim comes from my own runs on my own hardware.** I ran Krea 2 Turbo locally, generated the images, compared seeds, and wrote down what broke. The skill documents actual behavior. A model's idea of what should happen doesn't make the cut. If something is untested, it says so. If you find a claim that smells like a hallucination, open an issue and bring a seed.

## How the tests worked

Same checkpoint, same seed, one variable per prompt. If a clause changed the image, it stayed. If the model ignored it, it went into the failure table with the exact wording that failed. That's the whole method. (Yes, it is slower than asking a chatbot. That's the point.) No vibes, no "I asked another model and it agreed with me".

## Examples

Ten topics, two passes by DeepSeek v4.1 Flash: one with only this README and the list of files as context, one with the entire skill loaded. [The examples gallery](./examples/README.md) has both renders side by side and both prompts for every topic. It is the fastest way to see what the skill actually changes.

### Real world use

The skill is actively used on [rakshazi.me/blog](https://rakshazi.me/blog/), so if you want to see examples of consistent characters with various actions, objects, outfits, etc., check the images in the blog posts.

## From nothing to a rendered image

Four steps, and the agent walks them in one go when you ask for a picture rather than a prompt:

1. **Files.** `references/comfyui-install.md` names the three weights to download (`krea2_turbo_fp8_scaled`, the `qwen3vl_4b_fp8_scaled` encoder, `qwen_image_vae`), the folder each one goes in, and the download commands.
2. **Server.** One health check, and a clear answer when nothing is listening instead of a fake file path.
3. **Prompt.** The rest of this repo: sentences, camera, light, material, the right route reference.
4. **Render.** `references/rendering.md` holds the API graph, the shipped graphs in `assets/`, and `scripts/render.py`, which builds the graph, queues it, downloads the frame and writes a small webp you can actually look at.

```bash
python3 scripts/render.py --prompt "A photograph of a diner counter at 2am ..." --size 928x1152 --seed 424242
```

The scripts are stdlib Python plus Pillow: `render.py`, `inpaint.py`, `mask.py`, `compose.py`, `cutout.py`, `contact_sheet.py` and a `comfy.py` health check. `tests/` checks the graph wiring offline and validates every shipped graph against a live server's `/object_info`.

## What's inside

Everything the agent reads on demand lives in `references/`.

| File | What it does |
|---|---|
| `SKILL.md` | The entrypoint. Mental model, ComfyUI defaults, prompt order, workflow, the six checks every prompt gets, and a table of tested traps that points at the right reference. Start here. |
| `references/photoreal.md` | Camera, lens, film, light, texture. Skin tone and light temperature. Portraits, products, landscapes, architecture, heroes. |
| `references/krea2-core.md` | Poster text, speech bubbles, screens and app UI, staged props, character replacement, character consistency, composition modules, negative families, resolution table, reference reverse-engineering. |
| `references/reference-images.md` | Character and style references: two core-node wirings, `Picture N` prompts, the 0.25 layout split and its limits, reference-sheet rules, failure table. |
| `references/inpainting.md` | changing a picture that already exists. The edit LoRA and Ostris patch stack, the whole-picture prompt rule, removal and contradictions, what a mask cannot do, crop-render-composite for detail, framing the black fill, a failure table. |
| `references/comfyui-setup.md` | Prompt weighting and negative weights, LoRA strength, the RAW checkpoint, the enhancer, troubleshooting. |
| `references/comfyui-install.md` | Installing ComfyUI, where every file goes, the public Krea 2 file set with sizes, download recipes for Hugging Face and CivitAI, optional node packs, hardware, the verify step. |
| `references/rendering.md` | The API graph and its wiring rules, the queue loop, a scenes batch, a seed sweep, masked edits end to end, the size table, the failure table. |
| `references/poses.md` | The 11-field pose schema, usage, taxonomy, the field findings, and hands and held objects. |
| `references/pose-library.md` | 30 ready-to-paste pose blocks. Copy, paste, stop inventing poses from scratch. |
| `references/styles.md` | 289 style names, four full examples, two authoring formulas. |
| `references/adult.md` | 18+. The explicit (and the biggest) one. You know why you're here. |
| `references/megastructure.md` | Colossal architecture, megacities, orbital structures. |
| `references/colossal-monsters.md` | Kaiju, giant beasts, alien fauna. |
| `references/cosmic-horror.md` | Eldritch entities, impossible anatomy, dread. |
| `references/pure-organic-monsters.md` | Strictly biological giants. No metal, no mineral, no cheating. |
| `examples/` | Ten topics, each prompted twice (generic versus skill), with both renders side by side. |
| `scripts/` | The renderer and its helpers. Every script takes `--help` and prints one line naming the fix when it fails. |
| `assets/` | Five postable API-format graphs: txt2img, a LoRA stack, both reference routes, and the masked edit. |
| `tests/` | Graph wiring, mask geometry, cuts and composites offline; every shipped graph validated against a live server when one is reachable. |
| `evals/` | Maintenance harness. `trigger-queries.json` says what should activate the skill; `evals.json` says what a correct answer contains; `lint.py` fails when the body outgrows its budget or the same quoted phrase turns up in two files. |

## The adult one

Let's get this out of the way: `references/adult.md` is the reason half of you are here. Spoiler: it is also the most tested part of the repo, because of course it is.

It is 18+, blunt, and explicit. Register control, plain anatomy, arousal, fluids, position geometry, per-limb contact, a 13-variant solo matrix, multi-person scenes, and a failure table for what Krea 2 actually renders versus what it politely ignores. It covers glamour and boudoir too, if you want the soft version. If you want the other thing, it doesn't blink.

The rule of the whole file: the model renders what you state and hedges the rest. Euphemism makes the image tasteful. Plain words make the image correct. That's the trade, and yes, it is exactly as awkward as it sounds when you write it down.

## The style index is an index

The `styles.md` file is 289 style names, four full paragraphs, and two formulas. The full 289-paragraph library lives in a workflow JSON on my machine, and I'm not going to pretend the repo contains text it doesn't. Use the names, steal the formulas, write the paragraph yourself.

## Install the skill

Clone it into your agent's skills directory.

Claude Code:

```bash
git clone https://github.com/rakshazi/krea2-prompting.git ~/.claude/skills/krea2-prompting
```

omp:

```bash
git clone https://github.com/rakshazi/krea2-prompting.git ~/.omp/agent/skills/krea2-prompting
```

Any runtime that loads `SKILL.md` folders works. Drop the folder in, restart the session, done. You've installed harder things. Keep the folder named `krea2-prompting`: the spec requires `name` to match the directory, and validators enforce it.

The frontmatter follows the [Agent Skills spec](https://github.com/agentskills/agentskills): `name`, `description`, `license`, `compatibility`, and a `metadata` block, with every reference file loaded only when the task reaches it. Validate a local copy with `pip install skills-ref` and `agentskills validate ./krea2-prompting`.

## Use

Ask for what you want, or ask for the whole thing:

- "Make a Krea 2 prompt for a rain-slicked neon alley at night, 16:9 hero crop."
- "Set up ComfyUI for Krea 2 on my 16 GB card and render that" (install, download, prompt, render).
- "Turn this reference photo into a prompt, keep the composition."
- "Give me a pose block for a figure carrying a goat over one shoulder."
- "Write an adult scene with the tested position geometry." (18+)

With ComfyUI reachable, the skill renders, reads the frame back and tells you what the frame actually shows. Without one, you get the prompt and the settings, and it says plainly that nothing was rendered. Add a negative prompt only when one specific artifact needs suppressing; at CFG 1.0 the negative branch is decorative.

## The short version

- Write sentences. Tag soup is a waste of Qwen3-VL.
- Lead with the subject. Order carries emphasis.
- Name the camera, lens, light, and material. `8k masterpiece` tells the model nothing about the light.
- CFG `1.0` in ComfyUI. The CLI's `0.0` will hand you noise.
- At 1.0 the negative branch is inert. State what you want.
- Change one variable per iteration, or you'll learn nothing.

## Credits, because none of this is mine

Krea 2 by [Krea AI](https://www.krea.ai/).
ComfyUI by the [ComfyUI project](https://comfy.org).
The basis for the skill is [buxinzi2233/krea2-prompting](https://github.com/buxinzi2233/krea2-prompting) (MIT).
The pose system is [@Zuanfilm](https://x.com/Zuanfilm)'s.
The style index came from public Krea 2 workflow notes.

I just ran the tests and wrote down what happened.

## License

Everything in this repo is [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The full text is in [`LICENSE`](LICENSE).

I don't care what you do with the skill. Run it, fork it, sell it, feed it to an agent, print it out and frame it. But I have opinions about open source, so SA it is. If you repackage it, the text stays open.

Generated images are yours. The license covers only the skill texts, while the output is outside its scope.

## TL;DR

- It is a Krea 2 Turbo prompting skill for ComfyUI.
- The adult file is explicit, tested, and 18+.
- Every "tested" claim is an actual local run. The AI wrote the prose; I generated the evidence.
- Clone it, ask for a prompt, stop guessing.
