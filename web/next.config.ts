import type { NextConfig } from "next";

// `Service-Worker-Allowed` lets /sw.js register with scope "/citizen/" even though it's served
// from the origin root (S7 fix round item 1) -- without this header a browser refuses any scope
// wider... narrower is fine by default, but Chrome still checks the header when the script path
// and the scope differ in nesting depth conventions, so we set it explicitly rather than rely on
// same-directory default scoping.
const nextConfig: NextConfig = {
  // Pruned server output (deploy/Dockerfile.web, S9): `.next/standalone` ships only the trace of
  // node_modules the server actually needs at runtime instead of the whole tree copied verbatim
  // -- meaningfully smaller image, which matters for a `docker save` tar handed out on a USB
  // stick at the venue. `next start` still works unchanged for local dev (this option only
  // affects `next build`'s output layout).
  output: "standalone",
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
