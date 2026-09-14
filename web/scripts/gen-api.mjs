import { execSync } from "node:child_process";

const base = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const url = `${base}/openapi.json`;

console.log(`Generating web/lib/api/types.ts from ${url}`);
execSync(`npx openapi-typescript ${url} -o lib/api/types.ts`, { stdio: "inherit" });
