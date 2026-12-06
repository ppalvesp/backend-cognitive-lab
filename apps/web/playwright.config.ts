import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

const apiDir = path.resolve(__dirname, "../api");
const winVenvPython = path.join(apiDir, ".venv", "Scripts", "python.exe");
const posixVenvPython = path.join(apiDir, ".venv", "bin", "python");
const pythonBin = fs.existsSync(winVenvPython)
  ? `"${winVenvPython}"`
  : fs.existsSync(posixVenvPython)
    ? `"${posixVenvPython}"`
    : "python";

const e2eDataDir = path.join(os.tmpdir(), "bcl_playwright_e2e_data");

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  use: {
    baseURL: "http://localhost:3100",
    trace: "on-first-retry",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: [
    {
      command: `${pythonBin} -m uvicorn app.main:app --host 127.0.0.1 --port 18080`,
      cwd: apiDir,
      url: "http://127.0.0.1:18080/health",
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        ...process.env,
        BCL_DESKTOP_MODE: "1",
        BCL_DATA_DIR: e2eDataDir,
        PREFER_LOCAL_OLLAMA: "false",
        OPENROUTER_API_KEY: "",
        CORS_ORIGINS: "http://localhost:3100,http://127.0.0.1:3100,http://localhost:3000",
      },
    },
    {
      command: "npx next dev --port 3100",
      cwd: __dirname,
      url: "http://localhost:3100",
      reuseExistingServer: false,
      timeout: 90_000,
      env: {
        ...process.env,
        NEXT_PUBLIC_API_URL: "http://127.0.0.1:18080",
      },
    },
  ],
});
