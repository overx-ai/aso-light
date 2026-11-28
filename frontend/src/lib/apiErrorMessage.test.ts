import { describe, expect, it } from "vitest";

import { apiErrorMessage } from "@/lib/api";

const axiosError = (detail: unknown) => ({ response: { data: { detail } } });

describe("apiErrorMessage", () => {
  it("joins the msg fields of a FastAPI 422 array detail", () => {
    const err = axiosError([
      { loc: ["body", "email"], msg: "value is not a valid email address", type: "value_error" },
      { loc: ["body", "password"], msg: "String should have at least 8 characters", type: "string_too_short" },
    ]);
    expect(apiErrorMessage(err, "fallback")).toBe(
      "value is not a valid email address; String should have at least 8 characters",
    );
  });

  it("returns a string detail as is", () => {
    expect(apiErrorMessage(axiosError("Bad credentials"), "fallback")).toBe("Bad credentials");
  });

  it("falls back when there is no usable detail", () => {
    expect(apiErrorMessage(new Error("Network Error"), "fallback")).toBe("fallback");
    expect(apiErrorMessage(axiosError({ code: 1 }), "fallback")).toBe("fallback");
  });
});
