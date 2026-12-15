---
name: diagram-generator
description: "Use whenever the user asks to draw, diagram, sketch, map or visualise how something works, flows or is structured - request or data flows, pipelines, architecture, process steps, org charts - even without the word diagram. Applies their house style. Not for data charts or graphs (use dataviz), or when Mermaid or PlantUML code is explicitly requested."
---

# Diagram generator

The user wants every diagram in one house style: sleek, minimalist, warm cream background, soft pastel circles holding line icons, a short bold label with one muted line beneath, thin maroon connectors. Flow diagrams get small dots gliding slowly along each connector so the direction of travel reads at a glance. Output is a standalone `.svg`.

## Style rules (the why: the user judges diagrams on calm and legibility)

- **Minimal text.** Label ≤ 4 words; optional sub-line ≤ ~8 words (two lines at most), saying what that step *does*. No legends, captions, footnotes or floating annotations, and never text stating what the layout already shows (e.g. "runs in parallel" beside a branch, step numbers on a chain): viewers infer it, and the user dislikes it. Edge labels only where a branch would otherwise be ambiguous (e.g. "approved" / "changes").
- **Colour does the work.** Each node gets its own tone so steps are distinguishable without text. Mark at most one node `focus` (the one the diagram is about); its soft ring is the only outline allowed.
- **No decoration.** No borders, shadows, gradients, grid lines or boxes around nodes. Whitespace separates things.
- **One idea per diagram.** Over ~9 nodes, split into two diagrams or group steps.
- An optional `title` box suits a quoted prompt, question or scenario that kicks the flow off.

## Workflow

1. **Flow or static?** Things moving through a system (requests, data, messages, approvals, a user journey) → `animate: true` (the default). Structure with no movement (org chart, hierarchy, component map) → `animate: false`.
2. **Write a spec** JSON in the scratchpad (format in the docstring at the top of `scripts/render.py`; no need to read further). Every node needs an `icon` from: chat, plug, folder, window, database, user, server, cloud, gear, lock, mail, check, file, globe, code, bolt, chart, search, spark, list, queue, key, bell, phone, card, shield. Tones: blue, peach, purple, green, teal, rose, amber, slate (default cycles). `direction: "down"` (default) suits a linear story; `"right"` suits branching or wide pipelines. Edges default to a chain in node order; give `edges` for branches, merges, loops and `dashed` async/optional paths (`"edges": []` for none).
3. **Render into the scratchpad and look:** `python3 <this skill>/scripts/render.py spec.json <scratchpad>/out.svg --png`, then Read the PNG. Treat every stderr warning (unknown icon, wrapped sub-line) as a fix: change the spec and re-render, likewise for overlaps or crowding (shorten text or switch direction). If no browser was found for the PNG, check the SVG text for long labels instead, and tell the user it wasn't visually checked.
4. **Deliver** by copying only the SVG to the path the user named, else `./<kebab-name>.svg`, and tell them the path. Say it animates when opened in a browser or embedded as an image in Markdown/HTML; Word and PowerPoint show it without the animation, so offer the PNG if they need a static copy.

## Diagrams the renderer can't lay out

Swimlanes, nested groups or boundaries, sequence diagrams, grids: hand-write the SVG, and still match the house style by reusing `render.py`'s constants (colours, `FONT`, `TONES`, `ICONS`, sizes, `SPEED`) and copying the markup it emits for nodes, arrow marker and the `<g class="flow">` dots (render a tiny spec and read its output). Group boundaries are soft rounded rects (`rx` 28) in a tone's fill at low opacity, never outlined. Keep the `prefers-reduced-motion` rule. Preview with `render.py --png-only file.svg` and look before delivering.
