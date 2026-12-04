/** @type {import('next').NextConfig} */
export default {
  output: "standalone",
  poweredByHeader: false,
  reactStrictMode: true,
  // En desarrollo el backend corre aparte: NEXT_PUBLIC no es necesario porque se usa la misma origen.
  async rewrites() {
    return process.env.DEV_API ? [{ source: "/api/:path*", destination: `${process.env.DEV_API}/api/:path*` }] : [];
  },
};
