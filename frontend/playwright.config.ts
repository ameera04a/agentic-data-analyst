import { defineConfig } from "@playwright/test";
const connected = process.env.ANALYST_CONNECTED_SMOKE === "1";
export default defineConfig({
  testDir: "./e2e",
  testMatch: connected ? "connected.spec.ts" : "workspace.spec.ts",
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:5173",
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
  },
  webServer: [
    ...(connected
      ? [
          {
            command:
              process.platform === "win32"
                ? "..\\.venv\\Scripts\\python.exe ..\\tests\\browser_backend.py"
                : "../.venv/bin/python ../tests/browser_backend.py",
            url: "http://127.0.0.1:8017/health/ready",
            timeout: 90000,
            reuseExistingServer: false,
          },
        ]
      : []),
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: false,
      env: {
        VITE_API_BASE_URL: connected
          ? "http://127.0.0.1:8017"
          : "http://127.0.0.1:8000",
      },
    },
  ],
  projects: [
    { name: "desktop", use: { viewport: { width: 1440, height: 1000 } } },
    { name: "mobile", use: { viewport: { width: 390, height: 844 } } },
  ],
});
