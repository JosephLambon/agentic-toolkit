---
name: feature-planner
description: "Plan a proposed feature, endpoint or implementation slice before coding. Not implementation, existing-code explanations, PR reviews or standalone diagrams."
---

# Feature planner

Produce a local decision document, not code, commits or external updates. Use the requested slice; for a multi-endpoint feature, propose an endpoint order and plan one independently testable slice at a time.

## Ground the plan

Read the repository instructions, supplied ticket/design and nearest analogous implementation. Trace callers through registration, policy, service, storage and response, including tests, configuration, identity provisioning and delivery. Follow cross-repo links only within authorised scope. Distinguish observed files, proposed changes, approved decisions and unverified deployment state. Never invent permission names, approvals or evidence. Ask only when missing context changes the design; otherwise label assumptions.

Use `/principles-first` if available: keep each rule in one place, prefer the simplest working design, separate responsibilities and omit speculative layers. Apply the following preferences to .NET features; adapt responsibilities to the actual stack elsewhere.

- API: group routes by resource, one mapping file per operation under `Endpoints/<Resource>/`. Pass the group, not mutable static state. Bind, authorise and translate HTTP outcomes here.
- Services: `Services/<Resource>/` for orchestration and validation. Keep HTTP, EF and `IQueryable` out. Infrastructure implements narrow service-owned persistence contracts; prefer LINQ projections in the store.
- Each layer owns `Models/` and `Mappers/`. Use typed mapping methods at actual boundaries, not AutoMapper or a shared model. Show the concrete files; explain absent mappings rather than inventing empty folders.
- For schema changes, define tables, keys and constraints in DbContext configuration. Generate EF Core migrations and snapshot; apply through deployment and in disposable integration tests, not API startup. No handwritten schema SQL or dev seed data. Reserve SQL scripts for separately approved access provisioning.
- Prefer self-explanatory names. Only necessary single-line comments explaining why; no summary blocks.

## Deliverables

Default to `artifacts/plans/<ticket>-<feature>.md` (lowercase kebab case; omit missing ticket). Use a Git-ignored location; verify with `git check-ignore` or use a private scratch directory and report it. Respect explicit output paths. Do not overwrite unrelated work. Use relative Markdown image links to sibling SVGs. Keep intermediate specs and PNGs in scratch.

Invoke `/diagram-generator` for all diagrams. If unavailable, deliver an explicitly incomplete text draft listing missing diagrams without broken embeds. No Mermaid or ASCII. Render and preview in **fresh scratch**: the preview replaces same-stem PNGs. Follow the skill's workflow for both animated flows. For the static Explorer exception use the helper below and diagram-generator's `--png-only` preview. Inspect each preview; fix overlaps, clipped labels and arrowheads (give curves a straight final segment). Honour reduced motion. If preview unavailable, check XML and labels and disclose the visual gap. Publish only verified SVGs and Markdown locally.

## Markdown contract

Start with `# <ticket and slice>: <outcome>` and one concrete call or action with representative, non-sensitive inputs. Use these headings in order:

1. **`## Planned file changes`** (prefix with the step number when supplied). Embed `<stem>-explorer.svg`. List **A** added, **M** modified, **D** deleted; grey means unchanged dependency. This is a proposed PR, not the current Git diff. Include every affected file, including tests, generated migrations, project references, CI and IaC, plus unchanged dependencies along the path. Exclude unrelated files. Group by repository and identify separate PRs.

   Write a UTF-8 inventory in scratch, one `status repo/path` per line, e.g. `A api/src/Endpoints/Orders/MapCreateOrder.cs` or `= web/src/client.ts`. Run `python "<feature-planner dir>/scripts/explorer.py" files.txt "<stem>-explorer.svg"` with actual paths and a fresh output file. It separates application/tests from infrastructure/pipelines. Use `python3` where appropriate.

2. **`## Auth considerations`**. Embed `<stem>-auth.svg`. Trace sign-in, token or session, policy, ownership and workload identity separately. Name verified clients, scopes, groups, roles and identities, never secrets or personal assignments. Include a group/access/role table where relevant, a file-to-enforcement table and evidence needed. Distinguish authentication failures, permission denials and least-privilege database grants. If public or unchanged, diagram the real boundary and explain why no new grant is needed.
3. **`## Mapping without AutoMapper`**. Name source and destination types, mapper files and trusted inputs. Keep business rules out. If none, say why.
4. **`## Request paths`**. Embed `<stem>.svg`. Label each node with layer and filename, describe behaviour beneath. Trace happy, denied, invalid and relevant retry, conflict, rollback or failure paths. Merge equivalent returns into one response node; avoid redundant labels. Explain observable outcomes, statuses and side effects in prose. For non-HTTP features follow the real event or command.
5. **`## Before coding`**. Separate prerequisites, unresolved decisions, rollout controls and exclusions. Do not reopen approved decisions.
6. **`## Red then green for each step`**. Number small failing-test-first increments with test paths, expected failure, minimum change, refactor and regression checks. Include repo-specific commands, controls and the proof to capture; distinguish local, simulated and deployed evidence.

Cross-check diagram filenames against the inventory, links against actual output files and access rules against tests. Return the plan link, material decisions and any blockers. Never claim the feature is implemented.
