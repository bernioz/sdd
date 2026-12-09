# SDD — Sistema de gestión documental

Next.js 16 + Payload CMS 4 (beta) + Tailwind v4. Originally exported from Figma Make
and adapted to run locally.

- `AGENTS.md` and `.figma/` are Figma Make's sandbox instructions/scripts. They describe
  Figma's hosted environment (`figma make verify-deploy`, hosted Payload backend) and
  do NOT apply to local development. Keep them so the repo can be re-imported into Make.
- Locally, Payload uses SQLite (`@payloadcms/db-sqlite`) at `data/payload.db`;
  uploads are stored in `media/`. Both are git-ignored.
- Package manager: pnpm 10 (`corepack pnpm ...` if pnpm isn't installed globally).
- After changing collections: `pnpm generate:types` and `pnpm generate:importmap`.
- Frontend: `src/app/(frontend)/` (main UI in `AppClient.tsx`, server actions in `actions.ts`).
  Payload admin/API: `src/app/(payload)/` — generated, avoid editing.
