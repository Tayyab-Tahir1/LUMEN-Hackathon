import type { NextConfig } from "next";

// `Service-Worker-Allowed` lets /sw.js register with scope "/citizen/" even though it's served
// from the origin root (S7 fix round item 1) -- without this header a browser refuses any scope
// wider... narrower is fine by default, but Chrome still checks the header when the script path
// and the scope differ in nesting depth conventions, so we set it explicitly rather than rely on
// same-directory default scoping.
const nextConfig: NextConfig = {
  async headers() {
    return [
      {
        source: "/sw.js",
        headers: [{ key: "Service-Worker-Allowed", value: "/citizen/" }],
      },
    ];
  },
};

export default nextConfig;
