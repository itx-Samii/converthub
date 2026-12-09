# Universal Full Stack Development Pack

## Installation
Extract the archive. Copy the contents of `universal-full-stack/` into your project root, including hidden `.agents/`. For an existing project merge AGENTS.md manually; do not overwrite existing instructions. The outer SKILL.md and agents metadata are for the orchestrator package and may be omitted for project installation.

- Codex: open the project root; use AGENTS.md and `.agents/skills/` as the project skill catalog.
- Claude Code: add `@AGENTS.md` to CLAUDE.md or explicitly ask it to read AGENTS.md; optionally copy individual skill folders to `.claude/skills/` if supported by your version.
- Cursor: explicitly reference AGENTS.md and the skill paths in chat or configure a project rule pointing to them. Native skill discovery varies by version.
- Antigravity: explicitly instruct the agent to read AGENTS.md and the relevant skill paths; configure native discovery according to your installed version.

No external service or runtime is required for the instruction pack itself. Actual development requires the project's runtime and available agent tools. Restart or reopen the workspace if discovery is stale. Check that the agent can name and read a selected skill before starting.

Example prompt: Read AGENTS.md and README-SKILLS.md. Select relevant skills and build a working file converter with real conversions, safe uploads and verified tests. Ask before paid services or production deployment.

## Sources and provenance
All bundled instructions are original, custom-written. They use established open development practices such as test-first development and evidence-based debugging. Optional upstream resources for a hybrid setup: https://github.com/obra/superpowers and https://github.com/openai/skills . No upstream code or skill text is vendored or installed automatically. Review upstream licenses and compatibility before adding them.

## Catalog (50 specialized skills)
| Skill | Responsibility |
|---|---|
| `brainstorming` | Explore product ideas and alternatives |
| `requirements-analysis` | Translate requests into testable requirements |
| `project-planning` | Plan new builds and substantial changes |
| `feasibility-analysis` | Assess technical and operational feasibility |
| `task-management` | Track multi-step implementation |
| `system-architecture` | Design application boundaries and data flows |
| `tech-stack-selection` | Select frameworks and infrastructure |
| `folder-structure` | Organize source files and modules |
| `design-patterns` | Choose maintainable software patterns |
| `scalability` | Plan capacity and bottleneck mitigation |
| `ui-design` | Design polished visual interfaces |
| `ux-design` | Design usable interaction flows |
| `design-system` | Create or maintain reusable design tokens and components |
| `responsive-design` | Adapt layouts across viewport sizes |
| `animations` | Implement purposeful motion |
| `frontend-development` | Implement client-side features |
| `component-development` | Build reusable interface components |
| `state-management` | Manage local, server and shared state |
| `accessibility` | Audit and improve accessible interaction |
| `seo` | Improve discoverability for public pages |
| `backend-development` | Implement server-side business logic |
| `api-development` | Design and implement API contracts |
| `database-design` | Design persistent data and migrations |
| `authentication` | Implement identity and session management |
| `authorization` | Enforce permissions and tenant isolation |
| `file-processing` | Implement uploads, downloads and conversions |
| `payment-integration` | Integrate payment providers |
| `ai-integration` | Integrate models and retrieval |
| `real-time-features` | Implement streaming or live updates |
| `third-party-integration` | Connect external services |
| `security-audit` | Review application security |
| `input-validation` | Validate untrusted inputs |
| `data-privacy` | Minimize and protect personal data |
| `dependency-security` | Review dependency risk |
| `secrets-management` | Protect credentials and configuration |
| `test-driven-development` | Develop behavior using test-first iteration |
| `unit-testing` | Test isolated logic |
| `integration-testing` | Test cooperating modules and services |
| `browser-testing` | Verify real user journeys in a browser |
| `systematic-debugging` | Diagnose defects before changing code |
| `performance-optimization` | Improve measured performance |
| `database-optimization` | Improve query performance safely |
| `code-review` | Review changes for defects and regressions |
| `refactoring` | Improve code structure without changing behavior |
| `cross-browser-compatibility` | Check browser and device support |
| `git-workflow` | Manage repository changes safely |
| `devops` | Build repeatable delivery automation |
| `deployment` | Prepare or perform authorized releases |
| `monitoring` | Instrument operational health |
| `documentation-verification` | Document and verify final deliverables |
