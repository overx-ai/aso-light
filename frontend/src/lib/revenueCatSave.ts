import type {
  RevenueCatCredentialCreate,
  RevenueCatCredentialUpdate,
} from "@/types";

export interface CredentialForm {
  name: string;
  projectId: string;
  rcAppId: string | null;
  secretKey: string;
}

export type CredentialRequest =
  | { method: "post"; body: RevenueCatCredentialCreate }
  | { method: "patch"; body: RevenueCatCredentialUpdate };

/** A blank key keeps the stored one, so only the edits are sent. */
export function credentialRequest(
  form: CredentialForm,
  edits: Partial<CredentialForm>,
): CredentialRequest {
  const projectId = form.projectId.trim();
  const name = form.name.trim() || projectId;
  const rcAppId = form.rcAppId?.trim() || null;
  const secretKey = form.secretKey.trim();
  if (secretKey) {
    return {
      method: "post",
      body: {
        name,
        project_id: projectId,
        rc_app_id: rcAppId,
        secret_key: secretKey,
      },
    };
  }
  return {
    method: "patch",
    body: {
      ...("name" in edits && { name }),
      ...("projectId" in edits && { project_id: projectId }),
      ...("rcAppId" in edits && { rc_app_id: rcAppId }),
    },
  };
}

/** RevenueCat apps, products, entitlements and offerings all belong to one project. */
export function changesConnection({ method, body }: CredentialRequest): boolean {
  return method === "post" || "project_id" in body;
}

/** `apps` is undefined until the project's list is loaded. */
export function appProblem(
  rcAppId: string | null,
  apps: { id: string }[] | undefined,
): string | null {
  if (!rcAppId || !apps || apps.some((app) => app.id === rcAppId)) return null;
  return `The app ${rcAppId} is not in the saved project, so product swaps cannot update RevenueCat. Correct the project ID or choose another app, then save.`;
}
