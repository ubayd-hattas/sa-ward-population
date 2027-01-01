// The private log error view (decision P25) exists only when this variable is "1".
// It is read here and nowhere in src/, so a normal build carries no trace of it.
const privateMap = process.env.NEXT_PUBLIC_PRIVATE_MAP === '1'

// The 2026-ward page is a route only when NEW_WARDS=1 (decision W24: publishing needs its own yes).
const newWards = process.env.NEW_WARDS === '1'

/** @type {import('next').NextConfig} */
const nextConfig = {
  // A static site: `next build` writes plain files to out/. There is no server.
  output: 'export',
  images: { unoptimized: true },
  trailingSlash: true,
  reactStrictMode: true,
  // A file called page.private.tsx is a route only in the private build, and page.newwards.tsx
  // only with NEW_WARDS=1. Otherwise the extension is not listed, so Next ignores the file and
  // never bundles what it imports.
  pageExtensions: [
    'tsx',
    'ts',
    ...(privateMap ? ['private.tsx'] : []),
    ...(newWards ? ['newwards.tsx'] : []),
  ],
  // The private build never writes to out/, which is the folder that gets deployed.
  ...(privateMap ? { distDir: 'out-private' } : {}),
}

export default nextConfig
