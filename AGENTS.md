# ConvertHub

Use the current checkout and preserve the existing skill pack in `skill/universal-full-stack/`. See [SKILLS.md](SKILLS.md) for this project's conversion workflows.

- Keep conversion capabilities in `backend/engines.py`. UI options must come from the live catalog.
- Run file parsers and external converters in the isolated worker. Pass argument arrays, and use randomized server paths and bounded resource limits.
- Enforce session ownership on edits, status checks, and downloads. Validate generated outputs with format-appropriate parsers.
- Run real fixtures through the affected endpoints and document the result in [TESTING.md](TESTING.md).
- See [PLAN.md](PLAN.md) for current work and [ARCHITECTURE.md](ARCHITECTURE.md) for boundaries.
