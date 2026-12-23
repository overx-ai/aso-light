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
