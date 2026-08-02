// Regenerates src/lib/api/generated/schema.ts from the backend's live OpenAPI
// schema. Run the backend first (cd backend && uvicorn app.main:app).
import { execSync } from "node:child_process";

const base = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
const out = "src/lib/api/generated/schema.ts";

console.log(`Generating ${out} from ${base}/openapi.json ...`);
execSync(`npx openapi-typescript ${base}/openapi.json -o ${out}`, { stdio: "inherit" });
