import path from "node:path";
import { fileURLToPath } from "node:url";
import { configDefaults, defineConfig } from "vitest/config";

const webRoot = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  resolve: {
    alias: {
      "@": webRoot,
    },
  },
  test: {
    environment: "jsdom",
    environmentOptions: {
      jsdom: { url: "http://localhost/" },
    },
    setupFiles: ["./tests/setup/rendered.ts"],
    include: ["tests/**/*.spec.ts", "tests/**/*.spec.tsx"],
    exclude: [...configDefaults.exclude, "tests/e2e/**"],
    testTimeout: 20000,
    hookTimeout: 45000,
    maxWorkers: process.platform === "win32" ? 6 : undefined,
    clearMocks: true,
    restoreMocks: true,
  },
});
