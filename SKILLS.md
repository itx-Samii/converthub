# ConvertHub skills

Project skills live in `skill/<name>/SKILL.md` alongside the original [Universal Full Stack pack](skill/universal-full-stack/README-SKILLS.md). Read a matching skill directly from the repository. To enable Codex discovery in a writable checkout, copy each desired skill directory to `.agents/skills/` at the project root and reopen the workspace. Personal installation can use `~/.agents/skills/`. The supplied workspace's root discovery directory is read-only, so this delivery keeps the source packages in `skill/`.

| Skill | When to read it |
| --- | --- |
| [universal-file-conversion](skill/universal-file-conversion/SKILL.md) | Catalog capability, detection, compatibility, and batch jobs |
| [pdf-toolkit](skill/pdf-toolkit/SKILL.md) | PDF page operations, extraction, protection, forms, and redaction |
| [image-processing](skill/image-processing/SKILL.md) | Image encoding, geometry, transparency, and metadata |
| [ffmpeg-processing](skill/ffmpeg-processing/SKILL.md) | Media handling, FFprobe, codecs, rates, and progress |
| [document-conversion](skill/document-conversion/SKILL.md) | Office and text document conversion |
| [spreadsheet-conversion](skill/spreadsheet-conversion/SKILL.md) | Tabular data, sheet settings, and formula behavior |
| [presentation-conversion](skill/presentation-conversion/SKILL.md) | Slides, raster exports, and previews |
| [archive-processing](skill/archive-processing/SKILL.md) | Packaging, bounded extraction, and encrypted archives |
| [ebook-conversion](skill/ebook-conversion/SKILL.md) | DRM-free books, manifests, and chapter order |
| [ocr-processing](skill/ocr-processing/SKILL.md) | Language packs, scanned pages, and searchable output |
| [secure-file-handling](skill/secure-file-handling/SKILL.md) | Untrusted uploads, ownership, storage, expiry, and worker isolation |
| [conversion-quality-assurance](skill/conversion-quality-assurance/SKILL.md) | Real fixtures, parser checks, and API/browser lifecycle |
| [docker-deployment](skill/docker-deployment/SKILL.md) | Containers, Compose, sandboxing, and release verification |

All thirteen skill packages passed Codex's structural validator and a check for implementation, security, and verification guidance. These skills guide future work across the product scope. The live catalog and [supported-format matrix](SUPPORTED_FORMATS.md) describe available operations.

Deployment work used the Universal Full Stack deployment and DevOps skills, the cloud runtime's Docker guidance, skill-creator, writing-skills, and verification-before-completion. See the final delivery and implementation progress for application-specific workflow and frontend skills.
