import { describe, expect, it } from "vitest";
import { formatClock, formatDuration, formatPercent, initials, shortDate } from "./format";

describe("formatClock", () => {
  it("formats seconds to clock", () => {
    expect(formatClock(0)).toBe("00:00");
    expect(formatClock(65)).toBe("01:05");
    expect(formatClock(3600)).toBe("1:00:00");
    expect(formatClock(3661)).toBe("1:01:01");
  });
});

describe("formatDuration", () => {
  it("formats human-readable durations", () => {
    expect(formatDuration(30)).toBe("30s");
    expect(formatDuration(300)).toBe("5min");
    expect(formatDuration(3660)).toBe("1h01min");
    expect(formatDuration(-5)).toBe("0s");
  });
});

describe("formatPercent", () => {
  it("handles null and fractions", () => {
    expect(formatPercent(null)).toBe("—");
    expect(formatPercent(undefined)).toBe("—");
    expect(formatPercent(0.5)).toBe("50%");
    expect(formatPercent(1)).toBe("100%");
  });
});

describe("shortDate", () => {
  it("truncates an ISO date", () => {
    expect(shortDate("2026-01-05")).toBe("01-05");
    expect(shortDate("x")).toBe("x");
  });
});

describe("initials", () => {
  it("extracts initials from a name", () => {
    expect(initials("Ana Souza")).toBe("AS");
    expect(initials("João")).toBe("J");
    expect(initials("")).toBe("?");
  });
});
