// The private ward map (task T5.4m, decision P11) exists only when this variable is "1".
// It is read here and nowhere in src/, so a normal build carries no trace of it.
const privateMap = process.env.NEXT_PUBLIC_PRIVATE_MAP === '1'

/** @type {import('next').NextConfig} */
const nextConfig = {
  // A static site: `next build` writes plain files to out/. There is no server.
  output: 'export',
  images: { unoptimized: true },
  trailingSlash: true,
  reactStrictMode: true,
  // A file called page.private.tsx is a route only in the private build. In a normal build the
  // extension is not listed, so Next ignores the file and never bundles what it imports.
  pageExtensions: privateMap ? ['tsx', 'ts', 'private.tsx'] : ['tsx', 'ts'],
  // The private build never writes to out/, which is the folder that gets deployed.
  ...(privateMap ? { distDir: 'out-private' } : {}),
}

export default nextConfig
