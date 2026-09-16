# How to write a report

A report is written after a core mission is finished, not after every small task. A core mission is something a hackathon judge would ask about: a new tool, a new pipeline stage, a data source, an evaluation run. One report per mission, one file per report, in this folder.

The reader is someone who was not in the room: a teammate who worked on another part, or a judge who has five minutes. Write so that they can explain the work to someone else afterwards.

## Rules

1. Plain language. Every sentence should make sense to a person who has not read the code. If a technical word is needed, say in half a sentence what it means.
2. Say what was accomplished before saying how. The first paragraph answers "what can the system do now that it could not do before?"
3. Show the mechanism as steps, in the order they happen. Five to ten steps is right. Each step is one sentence.
4. Say how we know it works. Name the checks that run, what they compare, and what would fail if the result were wrong. Give the test count.
5. Say what it does not do. Limits, refusals and known weak spots go in the report, not in a footnote. A judge who finds a limit we did not mention trusts the rest less.
6. Keep numbers few and exact. A number in the report must come from a test, a run or a measurement we can repeat.
7. No hedging, no marketing. "Finds", not "aims to find". "Does not", not "may not fully".
8. One page is the target. Two pages is the maximum. If it needs more, the mission was two missions.

## Template

Copy this and fill every section. Delete nothing.

```markdown
# <Mission name>

**Date:** <YYYY-MM-DD>   **Owner:** <name>   **Status:** done | done with limits

## What it does now
Two to four sentences. What a user can ask, what they get back.

## How it works
Numbered steps, one sentence each, in execution order.

## How we know it works
- Which automated checks run on every result and what they compare.
- Test count before and after, and the command to rerun them.
- One or two concrete results on our real data.

## What it does not do
- Limits, refusals and known failure modes, each with the reason.

## How to show it
The exact question or command that produces a good demo, and what to point at on screen.

## Decisions worth knowing
Choices that were not obvious, each with the reason, one line each.

## Files
Where the code, the checks and the tests live.
```

## Naming

`Reports/<YYYY-MM-DD>_<mission-name>.md`, lowercase, hyphens. Example: `2026-09-16_analytics-tools.md`.
