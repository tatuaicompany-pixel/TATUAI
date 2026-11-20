// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, UnauthorizedError, request, setUnauthorizedHandler } from "./http";

function jsonResponse(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  setUnauthorizedHandler(null);
});

describe("request", () => {
  it("adds Authorization header and parses JSON", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { ok: true }));
    vi.stubGlobal("fetch", fetchMock);

    const data = await request<{ ok: boolean }>("/test", { token: "abc" });
    expect(data.ok).toBe(true);

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer abc");
  });

  it("throws UnauthorizedError and calls handler on 401", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(401, { detail: "unauthorized" })));
    const handler = vi.fn();
    setUnauthorizedHandler(handler);

    await expect(request("/x", { token: "t" })).rejects.toBeInstanceOf(UnauthorizedError);
    expect(handler).toHaveBeenCalled();
  });

  it("throws ApiError with the detail message on 4xx", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(403, { detail: "Acesso negado" })));
    await expect(request("/x", { token: "t" })).rejects.toMatchObject({
      status: 403,
      message: "Acesso negado",
    });
  });

  it("throws a connection error on network failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("boom")));
    await expect(request("/x", {})).rejects.toBeInstanceOf(ApiError);
  });
});
