import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { notifications } from "@mantine/notifications";
import { isAxiosError } from "axios";
import api, { apiErrorMessage } from "@/lib/api";
import type {
  CredentialTestResult,
  PlayApp,
  PlayAppSyncResponse,
  PlayCredential,
  PlayFieldKind,
  PlayImagesReplaceResult,
  PlayImagesResponse,
  PlayImageType,
  PlayListingChange,
  PlayListingResponse,
  PlayListingUpdateResult,
} from "@/types";

const playKeys = {
  all: ["play"] as const,
  credentials: ["play", "credentials"] as const,
  apps: ["play", "apps"] as const,
  listing: (appId: number) => ["play", "apps", appId, "listing"] as const,
  images: (appId: number) => ["play", "apps", appId, "images"] as const,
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

export function usePlayListing(appId: number) {
  return useQuery({
    queryKey: playKeys.listing(appId),
    queryFn: async () =>
      (await api.get<PlayListingResponse>(`/play/apps/${appId}/listing`)).data,
    // A background refetch would move the `before` that pending edits are diffed
    // against, defeating the 409 check; refetch only on mount or invalidation.
    staleTime: Infinity,
    refetchOnMount: "always",
  });
}

export function useUpdatePlayListing(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: {
      changes: PlayListingChange[];
      send_for_review: boolean;
    }) =>
      (
        await api.put<PlayListingUpdateResult>(
          `/play/apps/${appId}/listing`,
          body,
        )
      ).data,
    onSuccess: (data) => {
      notifications.show({
        title: data.sent_for_review
          ? "Sent to Google review"
          : "Saved, held for review",
        message: `Updated ${data.languages.join(", ")}.`,
        color: "green",
      });
      // Awaited, so the page drops the published edits once the new listing is loaded.
      return queryClient.invalidateQueries({
        queryKey: playKeys.listing(appId),
      });
    },
    onError: (error) => {
      if (!isConflict(error)) notifyError("Could not publish the listing")(error);
    },
  });
}

export function isConflict(error: unknown): boolean {
  return isAxiosError(error) && error.response?.status === 409;
}

export function useTranslatePlayListing(appId: number) {
  return useMutation({
    mutationFn: async (body: {
      text: string;
      source_language: string;
      target_language: string;
      field_kind: PlayFieldKind;
    }) =>
      (
        await api.post<{ text: string }>(
          `/play/apps/${appId}/listing/translate`,
          body,
        )
      ).data,
    onError: notifyError("Translation failed"),
  });
}

export function usePlayImages(appId: number, language: string) {
  return useQuery({
    queryKey: [...playKeys.images(appId), language],
    queryFn: async () =>
      (
        await api.get<PlayImagesResponse>(`/play/apps/${appId}/images`, {
          params: { language },
        })
      ).data,
  });
}

export function useReplacePlayImages(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (data: {
      language: string;
      imageType: PlayImageType;
      files: File[];
      sendForReview: boolean;
    }) => {
      const formData = new FormData();
      data.files.forEach((file) => formData.append("files", file));
      formData.append("send_for_review", String(data.sendForReview));
      const response = await api.put<PlayImagesReplaceResult>(
        `/play/apps/${appId}/images/${data.language}/${data.imageType}`,
        formData,
        { headers: { "Content-Type": "multipart/form-data" } },
      );
      return response.data;
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: playKeys.images(appId) });
      notifications.show(
        data.skipped
          ? {
              title: "Images unchanged",
              message: "The selected files match the live images.",
              color: "blue",
            }
          : {
              title: "Images replaced",
              message: `Uploaded ${data.uploaded} image(s).`,
              color: "green",
            },
      );
    },
    onError: notifyError("Could not replace the images"),
  });
}
