import { describe, expect, it } from "vitest";
import { relativeTime } from "./time";

describe("relativeTime", () => {
  const now = new Date("2026-07-29T12:00:00Z");

  it("renders sub-5s as 'just now'", () => {
    expect(relativeTime(new Date("2026-07-29T11:59:57Z"), now)).toBe("just now");
  });

  it("renders seconds, minutes, hours, and days", () => {
    expect(relativeTime(new Date("2026-07-29T11:59:46Z"), now)).toBe("14s ago");
    expect(relativeTime(new Date("2026-07-29T11:55:00Z"), now)).toBe("5m ago");
    expect(relativeTime(new Date("2026-07-29T10:00:00Z"), now)).toBe("2h ago");
    expect(relativeTime(new Date("2026-07-26T12:00:00Z"), now)).toBe("3d ago");
  });

  it("falls back to a date beyond 30 days", () => {
    expect(relativeTime(new Date("2026-01-01T00:00:00Z"), now)).toBe(
      new Date("2026-01-01T00:00:00Z").toLocaleDateString(undefined, {
        year: "numeric",
        month: "short",
        day: "numeric",
      }),
    );
  });
});
