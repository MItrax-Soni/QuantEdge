import { describe, expect, it } from "vitest";

import { fmtDate, fmtMoney, fmtPct, signClass, toNum } from "@/lib/format";
import { safeNext } from "@/lib/safe-next";

describe("toNum", () => {
  it("parses decimal strings from the API and rejects non-finite values", () => {
    expect(toNum("1234.500000")).toBe(1234.5);
    expect(toNum(null)).toBeNull();
    expect(toNum("")).toBeNull();
    expect(toNum("NaN")).toBeNull();
    expect(toNum(Infinity)).toBeNull();
  });
});

describe("fmtMoney", () => {
  it("uses Indian digit grouping for INR and US grouping for USD", () => {
    expect(fmtMoney(1000000, "INR", 0)).toBe("₹10,00,000");
    expect(fmtMoney(1000000, "USD", 0)).toBe("$1,000,000");
  });
  it("renders missing values as an em dash instead of zero", () => {
    expect(fmtMoney(null, "USD")).toBe("—");
    expect(fmtMoney(undefined, "INR")).toBe("—");
  });
});

describe("fmtPct", () => {
  it("formats fractions as percentages with optional sign", () => {
    expect(fmtPct(0.0532)).toBe("5.32%");
    expect(fmtPct(0.0532, 1, true)).toBe("+5.3%");
    expect(fmtPct(-0.4459, 2, true)).toBe("-44.59%");
    expect(fmtPct(null)).toBe("—");
  });
});

describe("fmtDate", () => {
  it("treats ISO session dates as calendar dates (no timezone shift)", () => {
    expect(fmtDate("2026-12-11")).toBe("11 Dec 2026");
    expect(fmtDate(null)).toBe("—");
  });
});

describe("signClass", () => {
  it("maps sign to semantic colour classes", () => {
    expect(signClass(1)).toBe("text-positive");
    expect(signClass("-0.1")).toBe("text-negative");
    expect(signClass(0)).toBe("text-muted-foreground");
  });
});

describe("safeNext", () => {
  it("allows only same-origin relative paths", () => {
    expect(safeNext("/backtests/3?x=1")).toBe("/backtests/3?x=1");
    expect(safeNext("https://evil.example")).toBe("/overview");
    expect(safeNext("//evil.example")).toBe("/overview");
    expect(safeNext("/\\evil.example")).toBe("/overview");
    expect(safeNext(null)).toBe("/overview");
  });
});
