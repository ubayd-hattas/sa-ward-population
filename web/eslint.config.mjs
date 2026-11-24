import { defineConfig, globalIgnores } from 'eslint/config'
import nextVitals from 'eslint-config-next/core-web-vitals'

export default defineConfig([
  ...nextVitals,
  globalIgnores(['.next/**', 'out/**', 'out-private/**', 'public-private/**', 'node_modules/**', 'next-env.d.ts', 'public/**']),
])
