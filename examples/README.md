# Examples

Ten topics, prompted twice: first with only a file list as context, then with the entire skill. Each section below shows the two renders side by side, generic prompt on the left, skill prompt on the right; both prompts are published in the linked page.

> **Note:** the skill is actively used on [rakshazi.me/blog](https://rakshazi.me/blog/), so if you want to see examples of consistent characters with various actions, objects, outfits, etc., check the images in the blog posts.

## How these were generated

Two passes, ten topics each.

1. **File list only (generic pass, original run).** The model was given README.md and the list of the skill's files, without their contents and without any other details, and asked to generate ten prompts that might be relevant to the README contents and the file list. Those renders are untouched.
2. **Full skill (skill pass, regenerated).** A fresh agent loaded `SKILL.md` and the references each topic needs, was given the ten generic prompts as topic seeds only, and wrote one prompt per topic from the skill's own rules. It had no access to the earlier skill pass: `examples/` was off limits for the run, so the old answers could not leak into the new ones. Nothing was rendered during authoring, and the agent wrote no image itself.

Both passes were rendered with the same script at a fixed seed, 8 steps, CFG 1.0, 1152x1536, so the pairs differ only in the prompt. The canvas is pinned there to match the untouched generic renders; it sits off the skill's current default size, which is one of Krea 2's 1K anchors.

## [Window Portrait](./window-portrait.md)

| Generic | Skill |
|:---:|:---:|
| ![Window portrait generic](./window-portrait_generic.webp) | ![Window portrait skill](./window-portrait_skill.webp) |

## [Product Hero](./product-hero.md)

| Generic | Skill |
|:---:|:---:|
| ![Product hero generic](./product-hero_generic.webp) | ![Product hero skill](./product-hero_skill.webp) |

## [Arabesque](./arabesque.md)

| Generic | Skill |
|:---:|:---:|
| ![Arabesque generic](./arabesque_generic.webp) | ![Arabesque skill](./arabesque_skill.webp) |

## [Goat Carry](./goat-carry.md)

| Generic | Skill |
|:---:|:---:|
| ![Goat carry generic](./goat-carry_generic.webp) | ![Goat carry skill](./goat-carry_skill.webp) |

## [Poster Text](./poster-text.md)

| Generic | Skill |
|:---:|:---:|
| ![Poster text generic](./poster-text_generic.webp) | ![Poster text skill](./poster-text_skill.webp) |

## [Film Noir](./film-noir.md)

| Generic | Skill |
|:---:|:---:|
| ![Film noir generic](./film-noir_generic.webp) | ![Film noir skill](./film-noir_skill.webp) |

## [Megastructure](./megastructure.md)

| Generic | Skill |
|:---:|:---:|
| ![Megastructure generic](./megastructure_generic.webp) | ![Megastructure skill](./megastructure_skill.webp) |

## [Kaiju](./kaiju.md)

| Generic | Skill |
|:---:|:---:|
| ![Kaiju generic](./kaiju_generic.webp) | ![Kaiju skill](./kaiju_skill.webp) |

## [Cosmic Horror](./cosmic-horror.md)

| Generic | Skill |
|:---:|:---:|
| ![Cosmic horror generic](./cosmic-horror_generic.webp) | ![Cosmic horror skill](./cosmic-horror_skill.webp) |

## [Boudoir](./boudoir.md)

| Generic | Skill |
|:---:|:---:|
| ![Boudoir generic](./boudoir_generic.webp) | ![Boudoir skill](./boudoir_skill.webp) |
