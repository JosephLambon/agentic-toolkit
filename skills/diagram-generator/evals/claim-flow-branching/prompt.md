---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

Can you diagram how a customer's claim moves through our system? They submit it on the web portal, it hits the API gateway, gets put on a queue, then a fraud check and document OCR run in parallel, results land in the claims database and an adjuster gets notified. Save it as claim-flow.svg
