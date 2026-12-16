import { defineConfig, devices } from "@playwright/test";
import { randomBytes } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

/**
 * End-to-end tests run the real FastAPI backend against a dedicated PostgreSQL database
 * (E2E_DATABASE_URL, or backend/.e2e-db-url locally), which the API server command wipes and
 * re-seeds with fictional data. Never point it at data you want to keep. AI uses the offline
 * mock provider: no API key, no network.
 */
const backendDir = path.resolve(import.meta.dirname, "../backend");
const python =
  process.env.E2E_PYTHON ??
  path.join(backendDir, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const urlFile = path.join(backendDir, ".e2e-db-url");
const databaseUrl = process.env.E2E_DATABASE_URL ?? (existsSync(urlFile) ? readFileSync(urlFile, "utf8").trim() : "");
export const DEMO_PASSWORD = process.env.E2E_DEMO_PASSWORD ?? "e2e-demo-password";

const backendEnv = {
  APP_ENV: "development",
  DATABASE_URL: databaseUrl,
  DEMO_PASSWORD,
  JWT_SECRET: randomBytes(32).toString("hex"), // fresh per test run
  CORS_ORIGINS: '["http://localhost:5173"]',
  PUBLIC_APP_URL: "http://localhost:5173",
  AI_ENABLED: "true",
  AI_PROVIDER: "mock",
  EMAIL_ENABLED: "false",
  REMINDER_INTERVAL_SECONDS: "0",
  AUTH_RATE_LIMIT_PER_MINUTE: "200", // the suite signs in many times from one IP
  AI_PER_MINUTE: "100",
};

if (!databaseUrl || !/e2e/.test(databaseUrl.split("/").pop() ?? "")) {
  throw new Error("Set E2E_DATABASE_URL to a dedicated database whose name contains 'e2e'.");
}

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: "http://localhost:5173", trace: "retain-on-failure", acceptDownloads: true },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } }, grepInvert: /@mobile/ },
    { name: "mobile", use: { ...devices["Pixel 7"] }, grep: /@mobile/ },
  ],
  webServer: [
    {
      command: `"${python}" -m app.cli reset-db --yes && "${python}" -m uvicorn app.main:app --port 8000`,
      cwd: backendDir,
      url: "http://localhost:8000/ready",
      env: backendEnv,
      reuseExistingServer: false,
      timeout: 180_000,
    },
    {
      command: "npm run dev -- --strictPort",
      url: "http://localhost:5173",
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
