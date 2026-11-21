import { defineConfig } from 'vitest/config'

export default defineConfig({
  test: {
    include: ['tests/**/*.test.ts'],
    // The build test runs `next build`, which takes a while.
    testTimeout: 30_000,
    hookTimeout: 300_000,
  },
})
