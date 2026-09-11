import { describe, expect, it } from "vitest";
import {
  formatAmount,
  formatRawAmount,
  formatUsd,
  formatCompact,
  formatCount,
  formatPercent,
} from "./amount";

describe("formatUsd", () => {
  it("renders null/undefined as an em dash", () => {
    expect(formatUsd(null)).toBe("—");
    expect(formatUsd(undefined)).toBe("—");
  });

  it("uses 2dp for values >= 1", () => {
    expect(formatUsd("1284000000.00")).toBe("$1,284,000,000.00");
    expect(formatUsd("1.00000000")).toBe("$1.00");
  });

  it("shows enough significant digits for sub-cent memecoin prices", () => {
    expect(formatUsd("0.000002904")).toBe("$0.000002904");
  });

  it("preserves the sign", () => {
    expect(formatUsd("-2.56")).toBe("-$2.56");
  });

  it("supports compact mode", () => {
    expect(formatUsd("622808.36", { compact: true })).toBe("$622.81K");
  });
});

describe("formatCompact", () => {
  it("scales to K/M/B/T with a 2dp default", () => {
    expect(formatCompact("255575162.00")).toBe("255.58M");
    expect(formatCompact("1284000000.00")).toBe("1.28B");
    expect(formatCompact("999")).toBe("999.00");
  });

  it("keeps 2dp even for round hundreds", () => {
    expect(formatCompact("125000000000")).toBe("125.00B");
  });

  it("returns an em dash for missing values", () => {
    expect(formatCompact(null)).toBe("—");
  });
});

describe("formatAmount", () => {
  it("groups thousands on already-scaled amounts", () => {
    expect(formatAmount("12500")).toBe("12,500");
  });

  it("never loses precision on a raw base-unit amount beyond 2^53", () => {
    // 12,345,678,901,234,567 raw units at 9 decimals — well past Number.MAX_SAFE_INTEGER.
    expect(formatRawAmount("12345678901234567", 9)).toBe("12,345,678.901235");
  });
});

describe("formatCount", () => {
  it("renders zero as '0', not formatCompact's '0.00'", () => {
    // The bug this function exists to prevent: "0.00 trades indexed".
    expect(formatCount(0)).toBe("0");
    expect(formatCompact(0)).toBe("0.00");
  });

  it("groups thousands and never abbreviates", () => {
    expect(formatCount(20)).toBe("20");
    expect(formatCount(12405882)).toBe("12,405,882");
  });

  it("truncates rather than rounding a fractional count", () => {
    expect(formatCount("19.99")).toBe("19");
  });

  it("returns an em dash for missing values", () => {
    expect(formatCount(null)).toBe("—");
    expect(formatCount(undefined)).toBe("—");
  });
});

describe("formatPercent", () => {
  it("signs positive and negative values, and omits the sign at zero", () => {
    expect(formatPercent("-2.56")).toBe("-2.56%");
    expect(formatPercent("12.3")).toBe("+12.30%");
    expect(formatPercent("0")).toBe("0.00%");
  });
});
