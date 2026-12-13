import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, api, errorMessage } from "@/lib/api";

function mockFetch(status: number, body: unknown) {
  return vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(body === undefined ? null : JSON.stringify(body), { status }));
}

afterEach(() => vi.restoreAllMocks());

describe("api client", () => {
  it("builds same-origin URLs and drops empty query values", async () => {
    const f = mockFetch(200, []);
    await api.get("/instruments/search", { q: "INFY", market: "IN", exchange: undefined, asset_type: "" });
    expect(f).toHaveBeenCalledWith("/api/v1/instruments/search?q=INFY&market=IN", expect.objectContaining({ method: "GET", credentials: "same-origin" }));
  });

  it("surfaces the API error envelope as ApiError with request id", async () => {
    mockFetch(422, { error: { code: "validation_failed", message: "Invalid request", details: [{ loc: ["body", "quantity"], msg: "must be positive" }], request_id: "abc123" } });
    const err = (await api.post("/paper/orders", { quantity: -1 }).catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(422);
    expect(err.code).toBe("validation_failed");
    expect(err.requestId).toBe("abc123");
    expect(errorMessage(err)).toBe("Invalid request — quantity: must be positive");
  });

  it("reports network failures explicitly instead of returning empty data", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("fetch failed"));
    const err = (await api.get("/health").catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("network_error");
  });

  it("returns undefined for 204 responses", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(null, { status: 204 }));
    await expect(api.del("/watchlists/1")).resolves.toBeUndefined();
  });
});
