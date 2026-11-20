import { existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const here = dirname(fileURLToPath(import.meta.url));

/** Tatu_Whisper lives in its own folder: TATU_WHISPER_DIR, or a `Tatu_Whisper` sibling of any parent folder. */
function findTatuWhisper(): string | null {
  const candidates = process.env.TATU_WHISPER_DIR ? [process.env.TATU_WHISPER_DIR] : [];
  for (let dir = here; dirname(dir) !== dir; dir = dirname(dir)) candidates.push(join(dir, "Tatu_Whisper"));
  const root = candidates.find((c) => existsSync(join(c, "frontend", "src", "index.ts")));
  return root ? resolve(root, "frontend", "src") : null;
}

const whisper = findTatuWhisper();

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { "@tatu-whisper": whisper ?? resolve(here, "src", "tatu-whisper-stub.tsx") },
    // The module has no node_modules of its own: resolve shared packages from EduTrack (single React copy).
    dedupe: ["react", "react-dom", "@testing-library/react"],
  },
  server: {
    port: 5173,
    fs: { allow: [here, ...(whisper ? [dirname(whisper)] : [])] },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}", ...(whisper ? [`${whisper.replace(/\\/g, "/")}/**/*.test.{ts,tsx}`] : [])],
  },
});
