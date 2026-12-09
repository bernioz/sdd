<img src="assets/icon.svg" width="64" height="64" alt="">

# SDD — Sistema de gestión documental

Centraliza documentos, permisos y aprobaciones para equipos. Diseño generado en
Figma Make y adaptado para ejecutarse localmente.

**Stack:** Next.js 16 · Payload CMS 4 (beta) · SQLite · Tailwind CSS v4 · React 19

## Requisitos

- Node.js 24+
- pnpm 10 (o `corepack pnpm`, incluido con Node)

## Puesta en marcha

```bash
cp .env.example .env      # ajusta PAYLOAD_SECRET
pnpm install
pnpm dev
```

- App: http://localhost:3000
- Panel admin (Payload): http://localhost:3000/admin — la primera vez te pide crear el usuario administrador.

La base de datos SQLite se crea sola en `data/payload.db` y los archivos subidos se
guardan en `media/` (ambos ignorados por git).

## Scripts

| Comando | Descripción |
| --- | --- |
| `pnpm dev` | Servidor de desarrollo |
| `pnpm build` / `pnpm start` | Build y servidor de producción |
| `pnpm generate:types` | Regenera `src/payload-types.ts` tras cambiar colecciones |
| `pnpm generate:importmap` | Regenera el import map del admin de Payload |
| `pnpm format` | Formatea con oxfmt |

## Estructura

```
src/
  app/(frontend)/     UI de la app (AppClient.tsx, actions.ts)
  app/(payload)/      Admin y API de Payload (generado)
  collections/        Colecciones: Admins, Media, Folders, Tags, CreatedDocuments
  payload.config.ts   Configuración de Payload (SQLite)
.figma/               Scripts de Figma Make (solo para re-importar en Make)
```
