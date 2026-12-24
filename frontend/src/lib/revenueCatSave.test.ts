import { describe, expect, it } from "vitest";

import { appProblem, changesConnection, credentialRequest } from "@/lib/revenueCatSave";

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

describe("appProblem", () => {
  it("names a saved app that the project does not have", () => {
    expect(appProblem("app_1", [{ id: "app_1" }])).toBeNull();
    expect(appProblem("app_1", [{ id: "app_2" }])).toContain("app_1 is not in the saved project");
    expect(appProblem("app_1", [])).toContain("app_1 is not in the saved project");
  });

  it("says nothing without an app or before the list is loaded", () => {
    expect(appProblem(null, [])).toBeNull();
    expect(appProblem("app_1", undefined)).toBeNull();
  });
});

describe("changesConnection", () => {
  it("is true for another project or key, not for a name or an app", () => {
    const patch = (body: object) => changesConnection({ method: "patch", body });
    expect(patch({ project_id: "proj_2" })).toBe(true);
    expect(changesConnection(credentialRequest({ ...form, secretKey: "sk_1" }, { secretKey: "sk_1" }))).toBe(true);
    expect(patch({ name: "Prod", rc_app_id: "app_2" })).toBe(false);
  });
});
