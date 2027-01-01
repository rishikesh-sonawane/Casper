# Vendored agent skills

Skills copied into this repo so both the coding agent and Casper's own skill runtime
(`src/l6_agents/skills/`, last-plan.md P7) read them from the project instead of from
machine-global folders. Each directory holds a `SKILL.md`; references/assets stay next
to it.

| Skill | Upstream | License | Used for |
|---|---|---|---|
| `superdesign` | UI-tools/superdesign-skill | MIT | Interface direction and layout alternatives before component work |
| `dashboard-design` | UI-tools/dashboard-design-skill | MIT | Data-dense panels: run metrics, cost, latency views |
| `frontend-design-system`, `figma-design-system` | UI-tools/design-system-skill | MIT | Tokens, component contracts, Figma→code discipline |
| `unslop` | UI-tools/unslop | **CC-BY-4.0** (attribution required) | Anti-generic-UI review gate |
| `modern-web-guidance` | UI-tools/modern-web-guidance | Apache-2.0 | Platform-native web APIs, a11y, performance |
| `ag-ui-a2ui-integration` | UI-tools/ag-ui | MIT | Streaming agent-run events for the frontend |
| `threejs-*` (13) | UI-tools/threejs-skills | MIT | VRM avatar viewport: DPR caps, pause offscreen, loaders |
| `gsap-web`, `micro-interaction`, `page-transition-animation`, `lottie-animation`, `svg-animation`, `glassmorphism`, `ascii-animation`, `60fps-animation`, `accessible-animation` | AI-tools/.agents/skills | **unverified** | Motion system; `accessible-animation` enforces reduced-motion |
| `ponytail`, `ponytail-review`, `ponytail-audit` | AI-tools/ponytail | MIT | Code discipline: minimal diffs, debt and review passes |

## Caveats

- The nine animation skills were copied from `AI-tools/.agents/skills/`, which carries no
  LICENSE file. Provenance could not be established from the local copy. They are used as
  local reference only; remove them if redistribution matters.
- `UI-tools/ui-ux-pro-max-skill` is a gallery site, not a skill (no `SKILL.md`), so it was
  not vendored. `kubai-icons` (63 MB) is an icon library — P10 pulls individual files
  instead of vendoring the whole set.
