/** Authored line icons, one stroke weight (1.75) on a 24px grid. */
import type { ReactNode, SVGProps } from "react";

function Icon({ children, ...p }: SVGProps<SVGSVGElement> & { children: ReactNode }) {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth={1.75}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" {...p}>
      {children}
    </svg>
  );
}

export const Wave = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="M3 12h1M7 9v6M11 5v14M15 8v8M19 10v4M21 12h0" /></Icon>
);
export const Mic = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7" /></Icon>
);
export const Pause = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="M9 5v14M15 5v14" /></Icon>
);
export const Stop = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><rect x="6" y="6" width="12" height="12" rx="2.5" /></Icon>
);
export const CloudUp = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="M7 18a4.5 4.5 0 0 1-.5-8.97A6 6 0 0 1 18 8.5a4.75 4.75 0 0 1-.5 9.5" /><path d="M12 20v-7M9 15.5 12 12.5l3 3" /></Icon>
);
export const Check = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="m5 12.5 4.5 4.5L19 7.5" /></Icon>
);
export const Alert = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="M12 4 2.8 19.5h18.4L12 4Z" /><path d="M12 10v4.5M12 17.2v.1" /></Icon>
);
export const Expand = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7" /></Icon>
);
export const Shrink = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="M4 14h6v6M20 10h-6V4M10 14l-7 7M14 10l7-7" /></Icon>
);
export const ChevronRight = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="m9 5 7 7-7 7" /></Icon>
);
export const ChevronLeft = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="m15 5-7 7 7 7" /></Icon>
);
export const Cap = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="M2.5 9 12 4.5 21.5 9 12 13.5 2.5 9Z" /><path d="M6.5 11v4.5c0 1.4 2.5 3 5.5 3s5.5-1.6 5.5-3V11M21.5 9v5" /></Icon>
);
export const Book = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="M12 6.5C10 5 7 4.5 3.5 5v13c3.5-.5 6.5 0 8.5 1.5 2-1.5 5-2 8.5-1.5V5C17 4.5 14 5 12 6.5ZM12 6.5v13" /></Icon>
);
export const Search = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><circle cx="11" cy="11" r="6.5" /><path d="m16 16 4.5 4.5" /></Icon>
);
export const Sliders = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="M4 7h10M18 7h2M4 17h4M12 17h8" /><circle cx="16" cy="7" r="2" /><circle cx="10" cy="17" r="2" /></Icon>
);
export const Eye = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" /><circle cx="12" cy="12" r="2.75" /></Icon>
);
export const EyeOff = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="M4 4l16 16M10.6 6A9.6 9.6 0 0 1 12 5.5C18 5.5 21.5 12 21.5 12a17 17 0 0 1-2.6 3.4M6.4 7.6A16.5 16.5 0 0 0 2.5 12S6 18.5 12 18.5c1.6 0 3-.4 4.2-1M9.9 10a2.75 2.75 0 0 0 4 3.9" /></Icon>
);
export const Clipboard = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><rect x="6" y="4.5" width="12" height="16" rx="2.5" /><path d="M9.5 4.5V4a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v.5M9.5 10.5h5M9.5 14h5" /></Icon>
);
export const Copy = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><rect x="8.5" y="8.5" width="11" height="11" rx="2.5" /><path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5" /></Icon>
);
export const Spark = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="M12 3.5 13.8 9.2 19.5 11 13.8 12.8 12 18.5 10.2 12.8 4.5 11 10.2 9.2 12 3.5ZM19 17l.7 1.8 1.8.7-1.8.7L19 22l-.7-1.8-1.8-.7 1.8-.7L19 17Z" /></Icon>
);
export const Plus = (p: SVGProps<SVGSVGElement>) => (
  <Icon {...p}><path d="M12 5v14M5 12h14" /></Icon>
);
