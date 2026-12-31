import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  CLIENT_HEADER_NAME,
  CLIENT_HEADER_VALUE,
  createInvestigation,
  deleteInvestigation,
} from "../api/client";

describe("api client", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("attaches X-CID-Client and Content-Type on POST", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ schema_version: 6 }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );

    await createInvestigation({ log_text: "sample failure" });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [, init] = fetchMock.mock.calls[0];
    const headers = init?.headers as Record<string, string>;
    expect(headers[CLIENT_HEADER_NAME]).toBe(CLIENT_HEADER_VALUE);
    expect(headers["Content-Type"]).toBe("application/json");
  });

  it("parses structured 413 log_too_large error bodies", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          code: "log_too_large",
          field: "log_text",
          message: "Log exceeds 5,000,000 bytes.",
        }),
        { status: 413, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(createInvestigation({ log_text: "huge" })).rejects.toMatchObject({
      name: "ApiError",
      status: 413,
      code: "log_too_large",
      field: "log_text",
    });
  });

  it("attaches X-CID-Client on DELETE without Content-Type", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(null, { status: 204 }));

    await deleteInvestigation("inv-123");

    const [, init] = fetchMock.mock.calls[0];
    const headers = init?.headers as Record<string, string>;
    expect(headers[CLIENT_HEADER_NAME]).toBe(CLIENT_HEADER_VALUE);
    expect(headers["Content-Type"]).toBeUndefined();
    expect(ApiError).toBeDefined();
  });
});
