/** @type {import('next').NextConfig} */
const nextConfig = {
  // A static site: `next build` writes plain files to out/. There is no server.
  output: 'export',
  images: { unoptimized: true },
  trailingSlash: true,
  reactStrictMode: true,
}

export default nextConfig
