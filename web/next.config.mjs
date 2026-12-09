/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  images: { remotePatterns: [{ protocol: "https", hostname: "**.mlstatic.com" }] },
  // Estoque Pixel: página estática em public/estoque/index.html
  async rewrites() {
    return [{ source: "/estoque", destination: "/estoque/index.html" }];
  },
};
export default nextConfig;
