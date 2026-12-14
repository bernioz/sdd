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
- Frontend: `src/app/(frontend)/`. `AppClient.tsx` is the shell (session, sidebar, header);
  screens live in `pantallas/`, the Django API client/types in `lib/`. Next rewrites `/api/v1/*`
  to Django (`DJANGO_API_URL`, default `http://127.0.0.1:8000`). Everything, including «Crear archivo»
  (drafts + PDF generation in `backend/apps/redaccion/`), goes through Django; the frontend no
  longer uses Payload.
  Payload admin/API: `src/app/(payload)/` — generated, avoid editing.

## Backend Django (`backend/`)

Django 5.2 + DRF + PostgreSQL + Celery/Redis that will replace the Payload backend.
See `backend/README.md` (setup, `pytest`) and `backend/docs/supuestos.md` (assumptions/risks;
update it whenever a requirement gap is resolved). Business logic lives in each app's
`services.py`; every mutating service writes its audit event in the same transaction.
Work proceeds in phases defined by the user — do not start the next phase unprompted.
