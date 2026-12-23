import { describe, expect, it } from "vitest";

import { credentialRequest } from "@/lib/revenueCatSave";

const form = { name: "Prod", projectId: "proj_1", rcAppId: "app_1", secretKey: "" };

describe("credentialRequest", () => {
  it("sends only what changed when the key stays blank", () => {
    expect(credentialRequest(form, { name: "Prod" })).toEqual({
      method: "patch",
      body: { name: "Prod" },
    });
    expect(credentialRequest({ ...form, rcAppId: null }, { rcAppId: null, secretKey: " " })).toEqual({
      method: "patch",
      body: { rc_app_id: null },
    });
  });

  it("names the connection after the project when the name was emptied", () => {
    expect(credentialRequest({ ...form, name: " " }, { name: " " }).body).toEqual({ name: "proj_1" });
  });

  it("sends the whole connection with a new key", () => {
    expect(credentialRequest({ ...form, secretKey: "sk_1\n" }, { secretKey: "sk_1\n" })).toEqual({
      method: "post",
      body: { name: "Prod", project_id: "proj_1", rc_app_id: "app_1", secret_key: "sk_1" },
    });
  });
});
