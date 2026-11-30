/** @type {import('next').NextConfig} */
const nextConfig = {
  // In dev, proxy /api to the FastAPI backend so the browser talks to one origin.
  async rewrites() {
    const target = process.env.API_URL || "http://localhost:8000";
    return [{ source: "/api/:path*", destination: `${target}/api/:path*` }];
  },
};
export default nextConfig;
