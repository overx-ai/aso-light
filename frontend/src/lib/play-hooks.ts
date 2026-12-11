import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { notifications } from "@mantine/notifications";
import api, { apiErrorMessage } from "@/lib/api";
import type {
  CredentialTestResult,
  PlayApp,
  PlayAppSyncResponse,
  PlayCredential,
} from "@/types";

const playKeys = {
  all: ["play"] as const,
  credentials: ["play", "credentials"] as const,
  apps: ["play", "apps"] as const,
};

function notifyError(title: string) {
  return (error: unknown) =>
    notifications.show({
      title,
      message: apiErrorMessage(error, "Please try again."),
      color: "red",
    });
}

export function usePlayCredentials() {
  return useQuery({
    queryKey: playKeys.credentials,
    queryFn: async () =>
      (await api.get<PlayCredential[]>("/play/credentials")).data,
  });
}

export function useCreatePlayCredential() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (data: { name: string; key_file: File }) => {
      const formData = new FormData();
      formData.append("name", data.name);
      formData.append("key_file", data.key_file);
      const response = await api.post<PlayCredential>(
        "/play/credentials",
        formData,
        { headers: { "Content-Type": "multipart/form-data" } },
      );
      return response.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: playKeys.credentials });
      notifications.show({
        title: "Google Play key added",
        message: "Sync apps on the dashboard to see your Android apps.",
        color: "green",
      });
    },
    onError: notifyError("Could not add the Google Play key"),
  });
}

export function useDeletePlayCredential() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (credential: PlayCredential) => {
      await api.delete(`/play/credentials/${credential.id}`, {
        params: { confirm_app_count: credential.apps_count },
      });
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: playKeys.all }),
    onError: notifyError("Could not delete the Google Play key"),
  });
}

export function useTestPlayCredential() {
  return useMutation({
    mutationFn: async (id: number) =>
      (await api.post<CredentialTestResult>(`/play/credentials/${id}/test`))
        .data,
    onSuccess: (data) =>
      notifications.show({
        title: data.success ? "Connection successful" : "Connection failed",
        message: data.message,
        color: data.success ? "green" : "red",
      }),
    onError: notifyError("Could not test the Google Play key"),
  });
}

export function usePlayApps() {
  return useQuery({
    queryKey: playKeys.apps,
    queryFn: async () => (await api.get<PlayApp[]>("/play/apps")).data,
  });
}

export function useSyncPlayApps() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () =>
      (await api.post<PlayAppSyncResponse>("/play/apps/sync")).data,
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: playKeys.all });
      notifications.show(
        data.errors.length > 0
          ? {
              title: `Synced ${data.synced} Google Play app(s), with errors`,
              message: data.errors.join(" "),
              color: "orange",
              autoClose: false,
            }
          : {
              title: "Google Play apps synced",
              message: `Synced ${data.synced} app(s) from Google Play.`,
              color: "green",
            },
      );
    },
    onError: notifyError("Google Play sync failed"),
  });
}
