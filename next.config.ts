import { withPayload } from '@payloadcms/next/withPayload'
import type { NextConfig } from 'next'
import path from 'path'
import { fileURLToPath } from 'url'

const __filename = fileURLToPath(import.meta.url)
const dirname = path.dirname(__filename)

const nextConfig: NextConfig = {
  webpack: (webpackConfig) => {
    webpackConfig.resolve.extensionAlias = {
      '.cjs': ['.cts', '.cjs'],
      '.js': ['.ts', '.tsx', '.js', '.jsx'],
      '.mjs': ['.mts', '.mjs'],
    }

    return webpackConfig
  },
  turbopack: {
    root: path.resolve(dirname),
  },
  // Don't let Next.js append its own rules to AGENTS.md (that file is for Figma Make).
  agentRules: false,
  // La API de Django (backend/) se sirve en el mismo origen: así funcionan la
  // cookie de sesión y el CSRF. `beforeFiles` gana a la ruta /api/[...slug] de Payload.
  // Django exige la barra final (/auth/sesion/); sin esto Next la quita con un 308.
  skipTrailingSlashRedirect: true,
  async rewrites() {
    const backend = process.env.DJANGO_API_URL || 'http://127.0.0.1:8000'
    return {
      beforeFiles: [
        { source: '/api/v1/:path*/', destination: `${backend}/api/v1/:path*/` },
        { source: '/api/v1/:path*', destination: `${backend}/api/v1/:path*` },
      ],
      afterFiles: [],
      fallback: [],
    }
  },
  env: {
    NEXT_PUBLIC_SITE_URL: process.env.NEXT_PUBLIC_SITE_URL || 'http://localhost:3000',
  },
}

export default withPayload(nextConfig, { devBundleServerPackages: false })
