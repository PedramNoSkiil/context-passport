# Handoff profiles

`context-passport prompt PATH --profile NAME` renders the same validated
passport at different levels of detail. All profiles keep evidence references;
only the bulk material differs.

| profile | contents | evidence transcript | git detail |
|---|---|---|---|
| `full` (default) | everything | yes | full snapshot incl. diff |
| `compact` | goal, next steps, blockers, warnings (items capped) | no | one-line state |
| `developer` | all sections, verification, git | no | full snapshot incl. diff |
| `security` | redaction summary, warnings, excluded paths, blockers/constraints | no | warnings + excluded paths only |
| `task` | goal, decisions, next steps, blockers, verification | no | one-line state |

Choose `full` when the next agent will work unattended; choose `compact` to
paste into a chat; choose `security` when a reviewer needs the risk picture
without source diffs; choose `task` when continuing one specific work item.

The same profiles work through `render_markdown(data, profile=...)` for API use.
