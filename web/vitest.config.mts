import path from 'node:path'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  // Components are rendered to a string in some tests, and import through the "@/" alias.
  oxc: { jsx: { runtime: 'automatic' } },
  resolve: { alias: { '@': path.join(import.meta.dirname, 'src') } },
  test: {
    // Two tests run `next build`; they share web/public/data, so files run one at a time.
    fileParallelism: false,
    include: ['tests/**/*.test.ts'],
    // The build test runs `next build`, which takes a while.
    testTimeout: 30_000,
    hookTimeout: 300_000,
  },
})
