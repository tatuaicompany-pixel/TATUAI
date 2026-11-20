// Contract of the external Tatu_Whisper module (resolved by the "@tatu-whisper" alias in vite.config.ts).
declare module "@tatu-whisper" {
  import type { ComponentType } from "react";

  export interface WhisperSidebarProps {
    token: string | null;
    apiBase: string;
    role: "student" | "teacher" | "admin";
    onUnauthorized?: () => void;
  }
  export const WhisperSidebar: ComponentType<WhisperSidebarProps>;
}
