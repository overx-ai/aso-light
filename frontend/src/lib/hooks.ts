import {
  useIsMutating,
  useQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { notifications } from "@mantine/notifications";
import api, { apiErrorMessage } from "@/lib/api";
import { failedStepCount, unfinishedSummary } from "@/lib/cloneOperation";
import {
  availabilityUpdateToast,
  localizationSaveToast,
  priceApplyToast,
  rankingsRefreshToast,
} from "@/lib/resultToasts";
import { storeSaved } from "@/lib/unsavedEdits";
import type {
  ASCCredential,
  App,
  AppSyncResponse,
  CredentialTestResult,
  SubscriptionGroup,
  SubscriptionPrices,
  PricePreviewRequest,
  PricePreviewResponse,
  PriceApplyRequest,
  PriceApplyResponse,
  PricePointSyncResponse,
  PricePointCacheStatus,
  IAP,
  IAPPricesResponse,
  IAPPricePreviewResponse,
  Localization,
  LocalizationCreate,
  BulkLocalizationResponse,
  SubscriptionGroupCreate,
  SubscriptionGroupUpdate,
  SubscriptionCreate,
  SubscriptionUpdate,
  Subscription,
  SubscriptionAvailability,
  GroupLocalization,
  GroupLocalizationCreate,
  GroupLocalizationUpdate,
  IntroOffer,
  IntroOfferCreate,
  ReviewScreenshot,
  PriceResolveResponse,
  Territory,
  IndexStatus,
  AppAvailabilityResponse,
  AppAvailabilityUpdateRequest,
  GDPDataRow,
  PricePreset,
  PresetCreate,
  PresetUpdate,
  PriceExportItem,
  PriceImportResponse,
  KeywordImportOut,
  KeywordImportRow,
  KeywordTrackingResponse,
  CountryVisibility,
  KeywordSuggestion,
  KeywordSearchResult,
  KeywordRankingHistory,
  CrossLocalizationEntry,
  CompetitorApp,
  CompetitorKeywordResult,
  AppMetadataSnapshot,
  AppMetadataLocalization,
  MetadataKind,
  LocaleUpsertIn,
  BulkPreviewIn,
  BulkPreviewOut,
  BulkApplyIn,
  BulkApplyOut,
  TranslateIn,
  TranslateOut,
  KeywordCoverageOut,
  CrossLocalizationGridOut,
  CloneOperationOut,
  ClonePreviewResponse,
  CloneRequest,
  RCConnectionTestResponse,
  RCEntitlement,
  RCOffering,
  RCPackage,
  RCProduct,
  RevenueCatCredentialCreate,
  RevenueCatCredentialResponse,
  ReviewListOut,
  ReviewOut,
  ReviewResponseOut,
  DraftReplyIn,
  DraftReplyOut,
  TranslateReviewIn,
  TranslateReviewOut,
  ReplyIn,
  ReplyTone,
  ReviewTheme,
  VisibilityWatchListOut,
  VisibilitySnapshotOut,
  VisibilitySnapshotListOut,
  VisibilityWatchCreate,
  CompetitorSiteOut,
  CompetitorSitesOut,
  FullSovOut,
  GrowthRecommendationsOut,
  BrainstormOut,
  GapsOut,
  RankingRefresh,
  RankingsRefreshOut,
  ProposalsOut,
  ListingProposal,
  ListingBulkPreview,
  LocalizeOut,
  ListingExportSource,
} from "@/types";

function downloadBlob(blob: Blob, filename: string): void {
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.URL.revokeObjectURL(url);
}

export function errorToast(
  title: string,
  fallback: string,
): (error: unknown) => void {
  return (error: unknown) => {
    notifications.show({
      title,
      message: apiErrorMessage(error, fallback),
      color: "red",
    });
  };
}

// ---- Query Keys ----

export const queryKeys = {
  credentials: ["credentials"] as const,
  apps: ["apps"] as const,
  app: (id: string) => ["apps", id] as const,
  growthRecommendations: (appId: number) =>
    ["growth-recommendations", appId] as const,
  subscriptions: (appId: string) => ["subscriptions", appId] as const,
  subscriptionPrices: (appId: string, subId: string) =>
    ["subscriptionPrices", appId, subId] as const,
  subscriptionAvailability: (appId: string, subId: string) =>
    ["subscriptionAvailability", appId, subId] as const,
  iaps: (appId: string) => ["iaps", appId] as const,
  iapPrices: (appId: string, iapId: string) =>
    ["iapPrices", appId, iapId] as const,
  iapPricePointCacheStatus: (appId: string, iapId: string) =>
    ["iapPricePointCacheStatus", appId, iapId] as const,
  territories: ["territories"] as const,
  indexStatus: ["indexStatus"] as const,
  gdpData: ["gdpData"] as const,
  appAvailability: (appId: string) => ["appAvailability", appId] as const,
  presets: ["presets"] as const,
  keywords: (appId: string) => ["keywords", appId] as const,
  keywordsIn: (appId: string, country: string | null) =>
    ["keywords", appId, "list", country] as const,
  keywordVisibility: (appId: string) =>
    ["keywords", appId, "visibility"] as const,
  keywordRankings: (appId: string, trackingId: string) =>
    ["keywordRankings", appId, trackingId] as const,
  keywordSuggestions: (term: string, locale: string) =>
    ["keywordSuggestions", term, locale] as const,
  crossLocalization: ["crossLocalization"] as const,
  competitors: (appId: string) => ["competitors", appId] as const,
  pricePointCacheStatus: (appId: string, subId: string) =>
    ["pricePointCacheStatus", appId, subId] as const,
  subscriptionLocalizations: (appId: string, subId: string) =>
    ["subscriptionLocalizations", appId, subId] as const,
  groupLocalizations: (appId: string, groupId: string) =>
    ["groupLocalizations", appId, groupId] as const,
  introOffers: (appId: string, subId: string) =>
    ["introOffers", appId, subId] as const,
  iapLocalizations: (appId: string, iapId: string) =>
    ["iapLocalizations", appId, iapId] as const,
  subscriptionScreenshot: (appId: string, subId: string) =>
    ["subscriptionScreenshot", appId, subId] as const,
  iapScreenshot: (appId: string, iapId: string) =>
    ["iapScreenshot", appId, iapId] as const,
  appMetadata: (appId: string | number) => ["app-metadata", appId] as const,
  keywordCoverage: (appId: string | number) =>
    ["keyword-coverage", appId] as const,
  listingBrainstorm: (appId: number, storefront: string) =>
    ["listing-brainstorm", appId, storefront] as const,
  listingGaps: (appId: number) => ["listing-gaps", appId] as const,
  crossLocalizationGrid: ["cross-localization-grid"] as const,
  cloneOperation: (appId: string, opId: number) =>
    ["clone-operation", appId, opId] as const,
  cloneOperations: (appId: string) => ["clone-operations", appId] as const,
  rcCredential: (appId: string) => ["rc-credential", appId] as const,
  rcProducts: (appId: string) => ["rc-products", appId] as const,
  rcApps: (appId: string) => ["rc-apps", appId] as const,
  rcEntitlements: (appId: string) => ["rc-entitlements", appId] as const,
  rcOfferings: (appId: string) => ["rc-offerings", appId] as const,
  rcPackages: (appId: string, offeringId: string) =>
    ["rc-packages", appId, offeringId] as const,
  reviews: (
    appId: number,
    filters: { territory?: string; rating?: number; has_response?: boolean },
  ) =>
    [
      "reviews",
      appId,
      filters.territory ?? null,
      filters.rating ?? null,
      filters.has_response ?? null,
    ] as const,
  review: (appId: number, reviewId: string) =>
    ["review", appId, reviewId] as const,
  visibilityWatches: (appId: number) =>
    ["visibility-watches", appId] as const,
  visibilitySnapshots: (appId: number, watchId: number) =>
    ["visibility-snapshots", appId, watchId] as const,
  visibilitySov: (appId: number, days: number) =>
    ["visibility-sov", appId, days] as const,
};

// ---- Credential Hooks ----

export function useCredentials() {
  return useQuery({
    queryKey: queryKeys.credentials,
    queryFn: async () => {
      const response = await api.get<ASCCredential[]>("/credentials");
      return response.data;
    },
  });
}

export function useCreateCredential() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (data: {
      name: string;
      issuer_id: string;
      key_id: string;
      private_key_file: File;
    }) => {
      const formData = new FormData();
      formData.append("name", data.name);
      formData.append("issuer_id", data.issuer_id);
      formData.append("key_id", data.key_id);
      formData.append("private_key_file", data.private_key_file);

      const response = await api.post<ASCCredential>(
        "/credentials",
        formData,
        {
          headers: { "Content-Type": "multipart/form-data" },
        },
      );
      return response.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.credentials });
      notifications.show({
        title: "Credential created",
        message: "ASC credential has been added successfully.",
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Failed to create credential",
        message: "Could not add the credential. Please check your inputs.",
        color: "red",
      });
    },
  });
}

type CredentialToDelete = Pick<ASCCredential, "id" | "apps_count">;

export const deleteCredential = ({ id, apps_count }: CredentialToDelete) =>
  api.delete(`/credentials/${id}`, {
    params: { confirm_app_count: apps_count },
  });

export function useDeleteCredential() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (credential: CredentialToDelete) => {
      await deleteCredential(credential);
    },
    onSuccess: () =>
      notifications.show({
        title: "Credential deleted",
        message: "ASC credential has been removed.",
        color: "green",
      }),
    onError: errorToast(
      "Failed to delete credential",
      "Could not remove the credential. Please try again.",
    ),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.credentials });
      queryClient.invalidateQueries({ queryKey: queryKeys.apps });
    },
  });
}

export function useTestCredential() {
  return useMutation({
    mutationFn: async (id: number) => {
      const response = await api.post<CredentialTestResult>(
        `/credentials/${id}/test`,
      );
      return response.data;
    },
    onSuccess: (data) => {
      if (data.success) {
        notifications.show({
          title: "Connection successful",
          message: data.apps_count
            ? `Connected! Found ${data.apps_count} app(s).`
            : data.message,
          color: "green",
        });
      } else {
        notifications.show({
          title: "Connection failed",
          message: data.message,
          color: "red",
        });
      }
    },
    onError: () => {
      notifications.show({
        title: "Test failed",
        message: "Could not test the credential. Please try again.",
        color: "red",
      });
    },
  });
}

// ---- App Hooks ----

export function useApps() {
  return useQuery({
    queryKey: queryKeys.apps,
    queryFn: async () => {
      const response = await api.get<App[]>("/apps");
      return response.data;
    },
  });
}

export function useSyncApps() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const response = await api.post<AppSyncResponse>("/apps/sync");
      return response.data;
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.apps });
      notifications.show({
        title: "Apps synced",
        message: `Synced ${data.synced} app(s) from App Store Connect.`,
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Sync failed",
        message:
          "Could not sync apps. Make sure you have valid credentials configured.",
        color: "red",
      });
    },
  });
}

export function useApp(id: string) {
  return useQuery({
    queryKey: queryKeys.app(id),
    queryFn: async () => {
      const response = await api.get<App>(`/apps/${id}`);
      return response.data;
    },
    enabled: !!id,
  });
}

// ---- Subscription / Pricing Hooks ----

export function useSubscriptions(appId: string) {
  return useQuery({
    queryKey: queryKeys.subscriptions(appId),
    queryFn: async () => {
      const response = await api.get<SubscriptionGroup[]>(
        `/apps/${appId}/subscriptions`,
      );
      return response.data;
    },
    enabled: !!appId,
  });
}

export function useSubscriptionPrices(appId: string, subId: string) {
  return useQuery({
    queryKey: queryKeys.subscriptionPrices(appId, subId),
    queryFn: async () => {
      const response = await api.get<SubscriptionPrices>(
        `/apps/${appId}/subscriptions/${subId}/prices`,
      );
      return response.data;
    },
    enabled: !!appId && !!subId,
  });
}

export function useSubscriptionAvailability(appId: string, subId: string) {
  return useQuery({
    queryKey: queryKeys.subscriptionAvailability(appId, subId),
    queryFn: async () => {
      const response = await api.get<SubscriptionAvailability>(
        `/apps/${appId}/subscriptions/${subId}/availability`,
      );
      return response.data;
    },
    enabled: !!appId && !!subId,
  });
}

export function useSyncSubscriptionPrices() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      subId,
    }: {
      appId: string;
      subId: string;
    }) => {
      const response = await api.post<{
        prices_synced: number;
        price_points_synced: number;
      }>(`/apps/${appId}/subscriptions/${subId}/sync`);
      return response.data;
    },
    onSuccess: (data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.subscriptionPrices(variables.appId, variables.subId),
      });
      notifications.show({
        title: "Sync complete",
        message: `Synced ${data.prices_synced} prices and ${data.price_points_synced} price points from Apple.`,
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Sync failed",
        message:
          "Could not sync from Apple. Check your credentials and try again.",
        color: "red",
      });
    },
  });
}

export function usePreviewPrices() {
  return useMutation({
    mutationFn: async ({
      appId,
      subId,
      data,
    }: {
      appId: string;
      subId: string;
      data: PricePreviewRequest;
    }) => {
      const response = await api.post<PricePreviewResponse>(
        `/apps/${appId}/subscriptions/${subId}/prices/preview`,
        data,
      );
      return response.data;
    },
    onError: () => {
      notifications.show({
        title: "Preview failed",
        message: "Could not generate price preview. Please try again.",
        color: "red",
      });
    },
  });
}

export function useApplyPrices() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      subId,
      data,
    }: {
      appId: string;
      subId: string;
      data: PriceApplyRequest;
    }) => {
      const response = await api.post<PriceApplyResponse>(
        `/apps/${appId}/subscriptions/${subId}/prices/apply`,
        data,
      );
      return response.data;
    },
    onSuccess: (result, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.subscriptionPrices(
          variables.appId,
          variables.subId,
        ),
      });
      if (variables.data.intro_offer) {
        queryClient.invalidateQueries({
          queryKey: queryKeys.introOffers(variables.appId, variables.subId),
        });
      }
      notifications.show(priceApplyToast(result));
    },
    onError: errorToast(
      "Apply failed",
      "Could not apply prices to App Store Connect. Please try again.",
    ),
  });
}

// ---- Price Points Sync ----

export function usePricePointCacheStatus(appId: string, subId: string) {
  return useQuery({
    queryKey: queryKeys.pricePointCacheStatus(appId, subId),
    queryFn: async () => {
      const response = await api.get<PricePointCacheStatus>(
        `/apps/${appId}/subscriptions/${subId}/price-points/status`,
      );
      return response.data;
    },
    enabled: !!appId && !!subId,
  });
}

export function useSyncPricePoints() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      subId,
    }: {
      appId: string;
      subId: string;
    }) => {
      const response = await api.post<PricePointSyncResponse>(
        `/apps/${appId}/subscriptions/${subId}/price-points/sync`,
      );
      return response.data;
    },
    onSuccess: (data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.pricePointCacheStatus(
          variables.appId,
          variables.subId,
        ),
      });
      // Currency displayed in the price grid is derived from the
      // price-points cache, so invalidate the prices query too.
      queryClient.invalidateQueries({
        queryKey: queryKeys.subscriptionPrices(
          variables.appId,
          variables.subId,
        ),
      });
      notifications.show({
        title: "Price points synced",
        message: `Cached ${data.price_points_total} price points across ${data.territories_synced} territories.`,
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Sync failed",
        message: "Could not sync price points from Apple. Please try again.",
        color: "red",
      });
    },
  });
}

// ---- IAP Hooks ----

export function useIAPs(appId: string) {
  return useQuery({
    queryKey: queryKeys.iaps(appId),
    queryFn: async () => {
      const response = await api.get<IAP[]>(`/apps/${appId}/iaps`);
      return response.data;
    },
    enabled: !!appId,
  });
}

export function useIAPPrices(appId: string, iapId: string) {
  return useQuery({
    queryKey: queryKeys.iapPrices(appId, iapId),
    queryFn: async () => {
      const response = await api.get<IAPPricesResponse>(
        `/apps/${appId}/iaps/${iapId}/prices`,
      );
      return response.data;
    },
    enabled: !!appId && !!iapId,
  });
}

export function useSyncIAPPrices() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      iapId,
    }: {
      appId: string;
      iapId: string;
    }) => {
      const response = await api.post<{
        prices_synced: number;
        price_points_synced: number;
      }>(`/apps/${appId}/iaps/${iapId}/sync`);
      return response.data;
    },
    onSuccess: (data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.iapPrices(variables.appId, variables.iapId),
      });
      notifications.show({
        title: "Sync complete",
        message: `Synced ${data.prices_synced} prices from Apple.`,
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Sync failed",
        message:
          "Could not sync from Apple. Check your credentials and try again.",
        color: "red",
      });
    },
  });
}

export function usePreviewIAPPrices() {
  return useMutation({
    mutationFn: async ({
      appId,
      iapId,
      data,
    }: {
      appId: string;
      iapId: string;
      data: PricePreviewRequest;
    }) => {
      const response = await api.post<IAPPricePreviewResponse>(
        `/apps/${appId}/iaps/${iapId}/prices/preview`,
        data,
      );
      return response.data;
    },
    onError: () => {
      notifications.show({
        title: "Preview failed",
        message: "Could not generate price preview. Please try again.",
        color: "red",
      });
    },
  });
}

export function useApplyIAPPrices() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      iapId,
      data,
    }: {
      appId: string;
      iapId: string;
      data: PriceApplyRequest;
    }) => {
      const response = await api.post<PriceApplyResponse>(
        `/apps/${appId}/iaps/${iapId}/prices/apply`,
        data,
      );
      return response.data;
    },
    onSuccess: (result, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.iapPrices(variables.appId, variables.iapId),
      });
      notifications.show(priceApplyToast(result));
    },
    onError: () => {
      notifications.show({
        title: "Apply failed",
        message: "Could not apply prices to App Store Connect. Please try again.",
        color: "red",
      });
    },
  });
}

export function useResolveIAPPrice() {
  return useMutation({
    mutationFn: async ({
      appId,
      iapId,
      territory_code,
      price,
    }: {
      appId: string;
      iapId: string;
      territory_code: string;
      price: number;
    }) => {
      const response = await api.post<PriceResolveResponse>(
        `/apps/${appId}/iaps/${iapId}/prices/resolve`,
        { territory_code, price },
      );
      return response.data;
    },
  });
}

export function useIAPPricePointCacheStatus(appId: string, iapId: string) {
  return useQuery({
    queryKey: queryKeys.iapPricePointCacheStatus(appId, iapId),
    queryFn: async () => {
      const response = await api.get<PricePointCacheStatus>(
        `/apps/${appId}/iaps/${iapId}/price-points/status`,
      );
      return response.data;
    },
    enabled: !!appId && !!iapId,
  });
}

export function useSyncIAPPricePoints() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      iapId,
    }: {
      appId: string;
      iapId: string;
    }) => {
      const response = await api.post<PricePointSyncResponse>(
        `/apps/${appId}/iaps/${iapId}/price-points/sync`,
      );
      return response.data;
    },
    onSuccess: (data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.iapPricePointCacheStatus(
          variables.appId,
          variables.iapId,
        ),
      });
      queryClient.invalidateQueries({
        queryKey: queryKeys.iapPrices(variables.appId, variables.iapId),
      });
      notifications.show({
        title: "Price points synced",
        message: `Cached ${data.price_points_total} price points across ${data.territories_synced} territories.`,
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Sync failed",
        message: "Could not sync price points from Apple. Please try again.",
        color: "red",
      });
    },
  });
}

// ---- Localization Hooks ----

export function useSubscriptionLocalizations(appId: string, subId: string) {
  return useQuery({
    queryKey: queryKeys.subscriptionLocalizations(appId, subId),
    queryFn: async () => {
      const response = await api.get<Localization[]>(
        `/apps/${appId}/subscriptions/${subId}/localizations`,
      );
      return response.data;
    },
    enabled: !!appId && !!subId,
  });
}

export function useSaveSubscriptionLocalizations() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      subId,
      localizations,
    }: {
      appId: string;
      subId: string;
      localizations: LocalizationCreate[];
    }) => {
      const response = await api.post<BulkLocalizationResponse>(
        `/apps/${appId}/subscriptions/${subId}/localizations/bulk`,
        { localizations },
      );
      return response.data;
    },
    onSuccess: (result, variables) => {
      notifications.show(localizationSaveToast(result));
      return storeSaved(
        queryClient,
        queryKeys.subscriptionLocalizations(variables.appId, variables.subId),
        result.localizations,
      );
    },
    onError: () => {
      notifications.show({
        title: "Save failed",
        message: "Could not save localizations. Please try again.",
        color: "red",
      });
    },
  });
}

export function useIAPLocalizations(appId: string, iapId: string) {
  return useQuery({
    queryKey: queryKeys.iapLocalizations(appId, iapId),
    queryFn: async () => {
      const response = await api.get<Localization[]>(
        `/apps/${appId}/iaps/${iapId}/localizations`,
      );
      return response.data;
    },
    enabled: !!appId && !!iapId,
  });
}

export function useSaveIAPLocalizations() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      iapId,
      localizations,
    }: {
      appId: string;
      iapId: string;
      localizations: LocalizationCreate[];
    }) => {
      const response = await api.post<BulkLocalizationResponse>(
        `/apps/${appId}/iaps/${iapId}/localizations/bulk`,
        { localizations },
      );
      return response.data;
    },
    onSuccess: (result, variables) => {
      notifications.show(localizationSaveToast(result));
      return storeSaved(
        queryClient,
        queryKeys.iapLocalizations(variables.appId, variables.iapId),
        result.localizations,
      );
    },
    onError: () => {
      notifications.show({
        title: "Save failed",
        message: "Could not save localizations. Please try again.",
        color: "red",
      });
    },
  });
}

// ---- Price Resolve Hook ----

export function useResolvePrice() {
  return useMutation({
    mutationFn: async ({
      appId,
      subId,
      territory_code,
      price,
    }: {
      appId: string;
      subId: string;
      territory_code: string;
      price: number;
    }) => {
      const response = await api.post<PriceResolveResponse>(
        `/apps/${appId}/subscriptions/${subId}/prices/resolve`,
        { territory_code, price },
      );
      return response.data;
    },
  });
}

// ---- Review Screenshot Hooks ----

export function useSubscriptionScreenshot(appId: string, subId: string) {
  return useQuery({
    queryKey: queryKeys.subscriptionScreenshot(appId, subId),
    queryFn: async () => {
      const response = await api.get<ReviewScreenshot | null>(
        `/apps/${appId}/subscriptions/${subId}/review-screenshot`,
      );
      return response.data;
    },
    enabled: !!appId && !!subId,
  });
}

export function useUploadSubscriptionScreenshot() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      subId,
      file,
    }: {
      appId: string;
      subId: string;
      file: File;
    }) => {
      const formData = new FormData();
      formData.append("file", file);
      const response = await api.post<ReviewScreenshot>(
        `/apps/${appId}/subscriptions/${subId}/review-screenshot`,
        formData,
        { headers: { "Content-Type": "multipart/form-data" } },
      );
      return response.data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.subscriptionScreenshot(
          variables.appId,
          variables.subId,
        ),
      });
      notifications.show({
        title: "Screenshot uploaded",
        message: "Review screenshot uploaded successfully.",
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Upload failed",
        message: "Could not upload screenshot. Please try again.",
        color: "red",
      });
    },
  });
}

export function useIAPScreenshot(appId: string, iapId: string) {
  return useQuery({
    queryKey: queryKeys.iapScreenshot(appId, iapId),
    queryFn: async () => {
      const response = await api.get<ReviewScreenshot | null>(
        `/apps/${appId}/iaps/${iapId}/review-screenshot`,
      );
      return response.data;
    },
    enabled: !!appId && !!iapId,
  });
}

export function useUploadIAPScreenshot() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      iapId,
      file,
    }: {
      appId: string;
      iapId: string;
      file: File;
    }) => {
      const formData = new FormData();
      formData.append("file", file);
      const response = await api.post<ReviewScreenshot>(
        `/apps/${appId}/iaps/${iapId}/review-screenshot`,
        formData,
        { headers: { "Content-Type": "multipart/form-data" } },
      );
      return response.data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.iapScreenshot(variables.appId, variables.iapId),
      });
      notifications.show({
        title: "Screenshot uploaded",
        message: "Review screenshot uploaded successfully.",
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Upload failed",
        message: "Could not upload screenshot. Please try again.",
        color: "red",
      });
    },
  });
}

// ---- Territory & Index Hooks ----

export function useTerritories() {
  return useQuery({
    queryKey: queryKeys.territories,
    queryFn: async () => {
      const response = await api.get<Territory[]>("/territories");
      return response.data;
    },
    staleTime: 1000 * 60 * 60, // territories rarely change
  });
}

export function useIndexStatus() {
  return useQuery({
    queryKey: queryKeys.indexStatus,
    queryFn: async () => {
      const response = await api.get<IndexStatus>("/indices/status");
      return response.data;
    },
  });
}

export function useRefreshIndices() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const response = await api.post<{ refreshed: Record<string, number> }>(
        "/indices/refresh",
      );
      return response.data;
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.indexStatus });
      const total = Object.values(data.refreshed).reduce((sum, n) => sum + n, 0);
      notifications.show({
        title: "Indices refreshed",
        message: `Updated ${total} index entries across all types.`,
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Refresh failed",
        message: "Could not refresh economic indices. Please try again.",
        color: "red",
      });
    },
  });
}

export function useGDPData() {
  return useQuery({
    queryKey: queryKeys.gdpData,
    queryFn: async () => {
      const response = await api.get<GDPDataRow[]>("/indices/gdp");
      return response.data;
    },
    staleTime: 1000 * 60 * 60,
  });
}

export function useRefreshGDP() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const response = await api.post<{ refreshed: Record<string, number> }>(
        "/indices/refresh",
        null,
        { params: { index_type: "gdp_per_capita_ppp" } },
      );
      return response.data;
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.gdpData });
      queryClient.invalidateQueries({ queryKey: queryKeys.indexStatus });
      const count = data.refreshed.gdp_per_capita_ppp ?? 0;
      notifications.show({
        title: "GDP data refreshed",
        message: `Updated ${count} territories.`,
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "GDP refresh failed",
        message: "Could not refresh GDP data. Please try again.",
        color: "red",
      });
    },
  });
}

// ---- Preset Hooks ----

export function usePresets() {
  return useQuery({
    queryKey: queryKeys.presets,
    queryFn: async () => {
      const response = await api.get<PricePreset[]>("/presets");
      return response.data;
    },
  });
}

export function useCreatePreset() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (data: PresetCreate) => {
      const response = await api.post<PricePreset>("/presets", data);
      return response.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.presets });
      notifications.show({
        title: "Preset saved",
        message: "Price preset has been saved successfully.",
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Failed to save preset",
        message: "Could not save the preset. Please try again.",
        color: "red",
      });
    },
  });
}

export function useUpdatePreset() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ id, data }: { id: number; data: PresetUpdate }) => {
      const response = await api.put<PricePreset>(`/presets/${id}`, data);
      return response.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.presets });
      notifications.show({
        title: "Preset updated",
        message: "Price preset has been updated.",
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Failed to update preset",
        message: "Could not update the preset. Please try again.",
        color: "red",
      });
    },
  });
}

export function useDeletePreset() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: number) => {
      await api.delete(`/presets/${id}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.presets });
      notifications.show({
        title: "Preset deleted",
        message: "Price preset has been removed.",
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Failed to delete preset",
        message: "Could not remove the preset. Please try again.",
        color: "red",
      });
    },
  });
}

// ---- Keyword Hooks ----

export function useTrackedKeywords(
  appId: string,
  country: string | null = null,
) {
  return useQuery({
    queryKey: queryKeys.keywordsIn(appId, country),
    queryFn: async () => {
      const response = await api.get<KeywordTrackingResponse[]>(
        `/apps/${appId}/keywords`,
        { params: country ? { country } : {} },
      );
      return response.data;
    },
    enabled: !!appId,
  });
}

export function useKeywordVisibility(appId: string) {
  return useQuery({
    queryKey: queryKeys.keywordVisibility(appId),
    queryFn: async () => {
      const response = await api.get<CountryVisibility[]>(
        `/apps/${appId}/keywords/visibility`,
      );
      return response.data;
    },
    enabled: !!appId,
  });
}

export function useAddKeyword() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      text,
      locale,
    }: {
      appId: string;
      text: string;
      locale: string;
    }) => {
      const response = await api.post<KeywordTrackingResponse>(
        `/apps/${appId}/keywords`,
        { text, locale },
      );
      return response.data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.keywords(variables.appId),
      });
      notifications.show({
        title: "Keyword added",
        message: `Now tracking "${variables.text}".`,
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Failed to add keyword",
        message:
          "Could not add keyword. It may already be tracked.",
        color: "red",
      });
    },
  });
}

export function useImportKeywords() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      rows,
    }: {
      appId: string;
      rows: KeywordImportRow[];
    }) => {
      const response = await api.post<KeywordImportOut>(
        `/apps/${appId}/keywords/import`,
        { rows },
      );
      return response.data;
    },
    onSuccess: (_data, { appId }) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.keywords(appId) });
      queryClient.invalidateQueries({
        queryKey: queryKeys.keywordCoverage(Number(appId)),
      });
    },
    onError: errorToast("Import failed", "Could not import the keywords."),
  });
}

export function useRemoveKeyword() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      trackingId,
    }: {
      appId: string;
      trackingId: number;
    }) => {
      await api.delete(`/apps/${appId}/keywords/${trackingId}`);
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.keywords(variables.appId),
      });
      notifications.show({
        title: "Keyword removed",
        message: "Keyword tracking has been stopped.",
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Failed to remove keyword",
        message: "Could not remove keyword tracking. Please try again.",
        color: "red",
      });
    },
  });
}

export function useKeywordRankings(appId: string, trackingId: string) {
  return useQuery({
    queryKey: queryKeys.keywordRankings(appId, trackingId),
    queryFn: async () => {
      const response = await api.get<KeywordRankingHistory[]>(
        `/apps/${appId}/keywords/${trackingId}/rankings`,
      );
      return response.data;
    },
    enabled: !!appId && !!trackingId,
  });
}

export function useRefreshKeywordRankings() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ appId }: { appId: string }) => {
      const response = await api.post<RankingRefresh>(
        `/apps/${appId}/keywords/refresh`,
      );
      return response.data;
    },
    onSuccess: (data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.keywords(variables.appId),
      });
      notifications.show(rankingsRefreshToast(data));
    },
    onError: errorToast(
      "Refresh failed",
      "Could not refresh keyword rankings. Please try again.",
    ),
  });
}

export function useKeywordSuggestions(term: string, locale: string) {
  return useQuery({
    queryKey: queryKeys.keywordSuggestions(term, locale),
    queryFn: async () => {
      const response = await api.get<KeywordSuggestion[]>(
        "/keywords/suggestions",
        { params: { term, locale } },
      );
      return response.data;
    },
    enabled: term.length >= 2,
    staleTime: 1000 * 60 * 5,
  });
}

export function useKeywordSearch() {
  return useMutation({
    mutationFn: async ({
      term,
      country,
    }: {
      term: string;
      country: string;
    }) => {
      const response = await api.post<KeywordSearchResult[]>(
        "/keywords/search",
        null,
        { params: { term, country } },
      );
      return response.data;
    },
    onError: errorToast(
      "Search failed",
      "Could not search keywords. Please try again.",
    ),
  });
}

export function useCrossLocalization() {
  return useQuery({
    queryKey: queryKeys.crossLocalization,
    queryFn: async () => {
      const response = await api.get<CrossLocalizationEntry[]>(
        "/keywords/cross-localization",
      );
      return response.data;
    },
    staleTime: 1000 * 60 * 60,
  });
}

export function useCompetitors(appId: string) {
  return useQuery({
    queryKey: queryKeys.competitors(appId),
    queryFn: async () => {
      const response = await api.get<CompetitorApp[]>(
        `/apps/${appId}/competitors`,
      );
      return response.data;
    },
    enabled: !!appId,
  });
}

export function useAddCompetitor() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      asc_app_id,
      name,
      bundle_id,
    }: {
      appId: string;
      asc_app_id: string;
      name: string;
      bundle_id?: string;
    }) => {
      const response = await api.post<CompetitorApp>(
        `/apps/${appId}/competitors`,
        { asc_app_id, name, bundle_id },
      );
      return response.data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.competitors(variables.appId),
      });
      notifications.show({
        title: "Competitor added",
        message: `Now tracking competitor "${variables.name}".`,
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Failed to add competitor",
        message: "Could not add the competitor. Please try again.",
        color: "red",
      });
    },
  });
}

export function useRemoveCompetitor() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      appId,
      competitorId,
    }: {
      appId: string;
      competitorId: number;
    }) => {
      await api.delete(`/apps/${appId}/competitors/${competitorId}`);
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.competitors(variables.appId),
      });
      queryClient.invalidateQueries({
        queryKey: queryKeys.keywords(variables.appId),
      });
      notifications.show({
        title: "Competitor removed",
        message: "Competitor has been removed.",
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Failed to remove competitor",
        message: "Could not remove the competitor. Please try again.",
        color: "red",
      });
    },
  });
}

export function useCompetitorKeywords() {
  return useMutation({
    mutationFn: async ({
      appId,
      competitorId,
    }: {
      appId: string;
      competitorId: number;
    }) => {
      const response = await api.post<CompetitorKeywordResult[]>(
        `/apps/${appId}/competitors/${competitorId}/keywords`,
      );
      return response.data;
    },
    onError: () => {
      notifications.show({
        title: "Check failed",
        message:
          "Could not check competitor keywords. Please try again.",
        color: "red",
      });
    },
  });
}

// ---- Export/Import Hooks ----

export function useExportPrices() {
  return useMutation({
    mutationFn: async ({
      subscriptionName,
      format,
      prices,
    }: {
      subscriptionName: string;
      format: "xlsx" | "csv";
      prices: PriceExportItem[];
    }) => {
      const response = await api.post(
        "/prices/export",
        {
          subscription_name: subscriptionName,
          format,
          prices,
        },
        { responseType: "blob" },
      );

      const extension = format === "csv" ? "csv" : "xlsx";
      const filename = `${subscriptionName.replace(/\s+/g, "_")}.${extension}`;
      downloadBlob(new Blob([response.data]), filename);
    },
    onSuccess: () => {
      notifications.show({
        title: "Export complete",
        message: "Price file has been downloaded.",
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Export failed",
        message: "Could not export prices. Please try again.",
        color: "red",
      });
    },
  });
}

export function useImportPrices() {
  return useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append("file", file);
      const response = await api.post<PriceImportResponse>(
        "/prices/import",
        formData,
        { headers: { "Content-Type": "multipart/form-data" } },
      );
      return response.data;
    },
    onSuccess: (data) => {
      notifications.show({
        title: "Import complete",
        message: `Imported ${data.count} price(s) from file.`,
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Import failed",
        message: "Could not import prices. Check the file format and try again.",
        color: "red",
      });
    },
  });
}

// ---- App Availability Hooks ----

export function useAppAvailability(appId: string) {
  return useQuery({
    queryKey: queryKeys.appAvailability(appId),
    queryFn: async () => {
      const response = await api.get<AppAvailabilityResponse>(
        `/apps/${appId}/availability`,
      );
      return response.data;
    },
    enabled: !!appId,
  });
}

export function useUpdateAppAvailability() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      appId,
      data,
    }: {
      appId: string;
      data: AppAvailabilityUpdateRequest;
    }) => {
      const response = await api.put<AppAvailabilityResponse>(
        `/apps/${appId}/availability`,
        data,
      );
      return response.data;
    },
    onSuccess: (data, variables) => {
      notifications.show(availabilityUpdateToast(data));
      return storeSaved(
        queryClient,
        queryKeys.appAvailability(variables.appId),
        data,
      );
    },
    onError: errorToast(
      "Update failed",
      "Could not update availability. Please try again.",
    ),
  });
}

// ---- Subscription group / subscription / intro offer write-paths ----

/** Shared notification copy for the simple ASC write-path mutations below. */
interface NotifyCopy {
  successTitle: string;
  successMessage: string;
  errorTitle: string;
  errorFallback: string;
}

/**
 * Build a useMutation config that runs `mutationFn`, invalidates the given
 * query keys on success, and shows a green/red toast on result.
 *
 * Hand-rolled instead of inlined because we have 6 near-identical
 * group/sub/intro-offer write paths and the boilerplate dwarfed the unique
 * lines.
 */
function useNotifyingMutation<TVars, TData>(
  mutationFn: (vars: TVars) => Promise<TData>,
  invalidateKeys: readonly (readonly unknown[])[],
  copy: NotifyCopy,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: () => {
      for (const key of invalidateKeys) {
        queryClient.invalidateQueries({ queryKey: key });
      }
      notifications.show({
        title: copy.successTitle,
        message: copy.successMessage,
        color: "green",
      });
    },
    onError: errorToast(copy.errorTitle, copy.errorFallback),
  });
}

export function useCreateSubscriptionGroup(appId: string) {
  return useNotifyingMutation(
    async (body: SubscriptionGroupCreate) => {
      const response = await api.post<SubscriptionGroup>(
        `/apps/${appId}/subscription-groups`,
        body,
      );
      return response.data;
    },
    [queryKeys.subscriptions(appId)],
    {
      successTitle: "Group created",
      successMessage: "Subscription group added.",
      errorTitle: "Create failed",
      errorFallback: "Could not create subscription group.",
    },
  );
}

export function useUpdateSubscriptionGroup(appId: string) {
  return useNotifyingMutation(
    async ({
      groupId,
      body,
    }: {
      groupId: string;
      body: SubscriptionGroupUpdate;
    }) => {
      const response = await api.patch<SubscriptionGroup>(
        `/apps/${appId}/subscription-groups/${groupId}`,
        body,
      );
      return response.data;
    },
    [queryKeys.subscriptions(appId)],
    {
      successTitle: "Group renamed",
      successMessage: "Subscription group updated.",
      errorTitle: "Update failed",
      errorFallback: "Could not rename group.",
    },
  );
}

export function useGroupLocalizations(appId: string, groupId: string) {
  return useQuery({
    queryKey: queryKeys.groupLocalizations(appId, groupId),
    queryFn: async () => {
      const response = await api.get<GroupLocalization[]>(
        `/apps/${appId}/subscription-groups/${groupId}/localizations`,
      );
      return response.data;
    },
    enabled: !!appId && !!groupId,
  });
}

export function useCreateGroupLocalization(appId: string, groupId: string) {
  return useNotifyingMutation(
    async (body: GroupLocalizationCreate) => {
      const response = await api.post<GroupLocalization>(
        `/apps/${appId}/subscription-groups/${groupId}/localizations`,
        body,
      );
      return response.data;
    },
    [queryKeys.groupLocalizations(appId, groupId)],
    {
      successTitle: "Localization added",
      successMessage: "Group localization saved.",
      errorTitle: "Create failed",
      errorFallback: "Could not add localization.",
    },
  );
}

export function useUpdateGroupLocalization(appId: string, groupId: string) {
  return useNotifyingMutation(
    async ({
      localizationId,
      body,
    }: {
      localizationId: string;
      body: GroupLocalizationUpdate;
    }) => {
      const response = await api.patch<GroupLocalization>(
        `/apps/${appId}/subscription-groups/${groupId}/localizations/${localizationId}`,
        body,
      );
      return response.data;
    },
    [queryKeys.groupLocalizations(appId, groupId)],
    {
      successTitle: "Localization updated",
      successMessage: "Group localization saved.",
      errorTitle: "Update failed",
      errorFallback: "Could not update localization.",
    },
  );
}

export function useCreateSubscription(appId: string, groupId: string) {
  return useNotifyingMutation(
    async (body: SubscriptionCreate) => {
      const response = await api.post<Subscription>(
        `/apps/${appId}/subscription-groups/${groupId}/subscriptions`,
        body,
      );
      return response.data;
    },
    [queryKeys.subscriptions(appId)],
    {
      successTitle: "Subscription created",
      successMessage: "New subscription added.",
      errorTitle: "Create failed",
      errorFallback: "Could not create subscription.",
    },
  );
}

export function useUpdateSubscription(appId: string) {
  return useNotifyingMutation(
    async ({
      subId,
      body,
    }: {
      subId: string;
      body: SubscriptionUpdate;
    }) => {
      const response = await api.patch<Subscription>(
        `/apps/${appId}/subscriptions/${subId}`,
        body,
      );
      return response.data;
    },
    [queryKeys.subscriptions(appId)],
    {
      successTitle: "Subscription updated",
      successMessage: "Metadata saved.",
      errorTitle: "Update failed",
      errorFallback: "Could not update subscription.",
    },
  );
}

export function useIntroOffers(appId: string, subId: string) {
  return useQuery({
    queryKey: queryKeys.introOffers(appId, subId),
    queryFn: async () => {
      const response = await api.get<IntroOffer[]>(
        `/apps/${appId}/subscriptions/${subId}/intro-offers`,
      );
      return response.data;
    },
    enabled: !!appId && !!subId,
  });
}

export function useCreateIntroOffer(appId: string, subId: string) {
  return useNotifyingMutation(
    async (body: IntroOfferCreate) => {
      const response = await api.post<IntroOffer>(
        `/apps/${appId}/subscriptions/${subId}/intro-offers`,
        body,
      );
      return response.data;
    },
    [queryKeys.introOffers(appId, subId)],
    {
      successTitle: "Offer created",
      successMessage: "Introductory offer added.",
      errorTitle: "Create failed",
      errorFallback: "Could not create offer.",
    },
  );
}

export function useDeleteIntroOffer(appId: string, subId: string) {
  return useNotifyingMutation(
    async (offerId: string) => {
      await api.delete(
        `/apps/${appId}/subscriptions/${subId}/intro-offers/${offerId}`,
      );
    },
    [queryKeys.introOffers(appId, subId)],
    {
      successTitle: "Offer deleted",
      successMessage: "Introductory offer removed.",
      errorTitle: "Delete failed",
      errorFallback: "Could not delete offer.",
    },
  );
}

// ---- Metadata Editor + Cross-Localization Hooks ----

export function useAppMetadata(appId: number) {
  return useQuery({
    queryKey: queryKeys.appMetadata(appId),
    queryFn: async (): Promise<AppMetadataSnapshot | null> => {
      const response = await api.get<AppMetadataSnapshot | "">(
        `/apps/${appId}/metadata`,
      );
      // Backend returns 204 No Content when the app has never been synced.
      if (response.status === 204) return null;
      return (response.data || null) as AppMetadataSnapshot | null;
    },
    enabled: !!appId,
    staleTime: 60_000,
  });
}

export function useSyncMetadata() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (appId: number): Promise<AppMetadataSnapshot> => {
      const response = await api.post<AppMetadataSnapshot>(
        `/apps/${appId}/metadata/sync`,
      );
      return response.data;
    },
    onSuccess: (_data, appId) => {
      invalidateMetadataDerived(queryClient, appId);
      notifications.show({
        title: "Metadata synced",
        message: "Pulled latest metadata from App Store Connect.",
        color: "green",
      });
    },
    onError: errorToast(
      "Sync failed",
      "Could not sync metadata from App Store Connect.",
    ),
  });
}

/**
 * Invalidate every cache that depends on an app's metadata snapshot. Editing,
 * creating, deleting, or bulk-applying a locale all change which keywords
 * appear where, so coverage must be refreshed alongside the snapshot.
 */
function invalidateMetadataDerived(
  queryClient: ReturnType<typeof useQueryClient>,
  appId: number,
): void {
  queryClient.invalidateQueries({ queryKey: queryKeys.appMetadata(appId) });
  queryClient.invalidateQueries({ queryKey: queryKeys.keywordCoverage(appId) });
}

export function useCreateLocale(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      kind,
      locale,
      body,
    }: {
      kind: MetadataKind;
      locale: string;
      body: LocaleUpsertIn;
    }): Promise<AppMetadataLocalization> => {
      const response = await api.post<AppMetadataLocalization>(
        `/apps/${appId}/metadata/${kind}/${locale}`,
        body,
      );
      return response.data;
    },
    onSuccess: () => {
      invalidateMetadataDerived(queryClient, appId);
      notifications.show({
        title: "Locale created",
        message: "New localization added.",
        color: "green",
      });
    },
    onError: errorToast("Create failed", "Could not create localization."),
  });
}

export function useUpdateLocale(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      kind,
      locale,
      body,
    }: {
      kind: MetadataKind;
      locale: string;
      body: LocaleUpsertIn;
    }): Promise<AppMetadataLocalization> => {
      const response = await api.patch<AppMetadataLocalization>(
        `/apps/${appId}/metadata/${kind}/${locale}`,
        body,
      );
      return response.data;
    },
    onSuccess: () => {
      invalidateMetadataDerived(queryClient, appId);
      notifications.show({
        title: "Locale updated",
        message: "Metadata saved.",
        color: "green",
      });
    },
    onError: errorToast("Update failed", "Could not update localization."),
  });
}

export function useDeleteLocale(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      kind,
      locale,
    }: {
      kind: MetadataKind;
      locale: string;
    }): Promise<void> => {
      await api.delete(`/apps/${appId}/metadata/${kind}/${locale}`);
    },
    onSuccess: () => {
      invalidateMetadataDerived(queryClient, appId);
      notifications.show({
        title: "Locale deleted",
        message: "Localization removed.",
        color: "green",
      });
    },
    onError: errorToast("Delete failed", "Could not delete localization."),
  });
}

export function usePreviewBulkMetadata(appId: number) {
  return useMutation({
    mutationFn: async (body: BulkPreviewIn): Promise<BulkPreviewOut> => {
      const response = await api.post<BulkPreviewOut>(
        `/apps/${appId}/metadata/bulk/preview`,
        body,
      );
      return response.data;
    },
    onError: errorToast("Preview failed", "Could not preview bulk update."),
  });
}

export function useApplyBulkMetadata(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: BulkApplyIn): Promise<BulkApplyOut> => {
      const response = await api.post<BulkApplyOut>(
        `/apps/${appId}/metadata/bulk/apply`,
        body,
      );
      return response.data;
    },
    onSuccess: (data) => {
      invalidateMetadataDerived(queryClient, appId);
      notifications.show({
        title: "Bulk apply complete",
        message: `Applied ${data.applied}, skipped ${data.skipped}, failed ${data.failed}.`,
        color: data.failed > 0 ? "yellow" : "green",
      });
    },
    onError: errorToast("Bulk apply failed", "Could not apply bulk update."),
  });
}

export function useTranslateMetadata(appId: number) {
  return useMutation({
    mutationFn: async (body: TranslateIn): Promise<TranslateOut> => {
      const response = await api.post<TranslateOut>(
        `/apps/${appId}/metadata/translate`,
        body,
      );
      return response.data;
    },
    onError: errorToast(
      "Translation failed",
      "Could not generate translations. Check ANTHROPIC_API_KEY.",
    ),
  });
}

export function useKeywordCoverage(appId: number) {
  return useQuery({
    queryKey: queryKeys.keywordCoverage(appId),
    queryFn: async (): Promise<KeywordCoverageOut> => {
      const response = await api.get<KeywordCoverageOut>(
        `/apps/${appId}/metadata/keyword-coverage`,
      );
      return response.data;
    },
    enabled: !!appId,
    staleTime: 60_000,
  });
}

// ---- Listing Optimizer Hooks ----

export function useListingBrainstorm(appId: number, storefront: string) {
  return useQuery({
    queryKey: queryKeys.listingBrainstorm(appId, storefront),
    queryFn: async (): Promise<BrainstormOut | null> => {
      const response = await api.get<BrainstormOut | null>(
        `/apps/${appId}/listing/brainstorm`,
        { params: { storefront } },
      );
      return response.data ?? null;
    },
    enabled: !!appId && storefront.length >= 2,
    staleTime: 60_000,
  });
}

export function useRunListingBrainstorm(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (storefront: string): Promise<BrainstormOut> => {
      const response = await api.post<BrainstormOut>(
        `/apps/${appId}/listing/brainstorm`,
        { storefront },
      );
      return response.data;
    },
    onSuccess: (data) => {
      queryClient.setQueryData(
        queryKeys.listingBrainstorm(appId, data.storefront),
        data,
      );
      queryClient.invalidateQueries({ queryKey: queryKeys.listingGaps(appId) });
    },
    onError: errorToast("Brainstorm failed", "Could not brainstorm keywords."),
  });
}

export function useListingGaps(appId: number) {
  return useQuery({
    queryKey: queryKeys.listingGaps(appId),
    queryFn: async (): Promise<GapsOut> => {
      const response = await api.get<GapsOut>(`/apps/${appId}/listing/gaps`);
      return response.data;
    },
    enabled: !!appId,
    staleTime: 60_000,
  });
}

export function useRefreshListingRankings(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (): Promise<RankingsRefreshOut> => {
      const response = await api.post<RankingsRefreshOut>(
        `/apps/${appId}/listing/rankings/refresh`,
      );
      return response.data;
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.listingGaps(appId) });
      queryClient.invalidateQueries({
        queryKey: queryKeys.keywords(String(appId)),
      });
      notifications.show(rankingsRefreshToast(data, data.territories));
    },
    onError: errorToast("Refresh failed", "Could not refresh rankings."),
  });
}

export function useProposeListing(appId: number) {
  return useMutation({
    mutationFn: async (storefront: string): Promise<ProposalsOut> => {
      const response = await api.post<ProposalsOut>(
        `/apps/${appId}/listing/proposals`,
        { storefront },
      );
      return response.data;
    },
    onError: errorToast(
      "Proposals failed",
      "Could not generate listing proposals.",
    ),
  });
}

function mergeBulkPreviews(
  into: Map<string, ListingBulkPreview>,
  previews: ListingBulkPreview[],
): void {
  for (const preview of previews) {
    const values = {
      ...(into.get(preview.field)?.values_by_locale ?? {}),
      ...preview.values_by_locale,
    };
    into.set(preview.field, {
      field: preview.field,
      value: null,
      target_locales: Object.keys(values),
      values_by_locale: values,
    });
  }
}

/** One click: the server localizes a bounded batch per call, so follow remaining_locales until done. */
export function useLocalizeListing(appId: number) {
  return useMutation({
    mutationFn: async ({
      proposal,
      storefront,
    }: {
      proposal: ListingProposal;
      storefront: string;
    }): Promise<LocalizeOut> => {
      const merged = new Map<string, ListingBulkPreview>();
      const localized: string[] = [];
      const warnings: string[] = [];
      const picks: LocalizeOut["picks"] = [];
      let locales: string[] | null = null;
      let last: LocalizeOut;
      do {
        const response = await api.post<LocalizeOut>(
          `/apps/${appId}/listing/localize`,
          { proposal, storefront, locales },
        );
        last = response.data;
        mergeBulkPreviews(merged, last.bulk_previews);
        localized.push(...last.localized_locales);
        warnings.push(...last.warnings);
        picks.push(...last.picks);
        locales = last.remaining_locales.length > 0 ? last.remaining_locales : null;
      } while (locales);
      return {
        ...last,
        bulk_previews: Array.from(merged.values()),
        localized_locales: Array.from(new Set(localized)),
        remaining_locales: [],
        warnings,
        picks,
      };
    },
    onError: errorToast("Localize failed", "Could not localize the proposal."),
  });
}

export function useExportListing(appId: number) {
  return useMutation({
    mutationFn: async (source: ListingExportSource): Promise<void> => {
      const response = await api
        .get(`/apps/${appId}/metadata/export`, {
          params: { source },
          responseType: "blob",
        })
        .catch(async (error) => {
          // A blob request delivers the JSON error body as a Blob too; parse it so
          // the API's detail ("localize first") reaches the notification.
          const data = error?.response?.data;
          if (data instanceof Blob) {
            try {
              error.response.data = JSON.parse(await data.text());
            } catch {
              // not JSON: keep the generic message
            }
          }
          throw error;
        });
      downloadBlob(new Blob([response.data]), `listing-${appId}-${source}.json`);
    },
    onError: errorToast("Export failed", "Could not export the listing."),
  });
}

export function useCrossLocalizationGrid() {
  return useQuery({
    queryKey: queryKeys.crossLocalizationGrid,
    queryFn: async (): Promise<CrossLocalizationGridOut> => {
      const response = await api.get<CrossLocalizationGridOut>(
        "/keywords/cross-localization-grid",
      );
      return response.data;
    },
    staleTime: Infinity,
  });
}

// ---------------------------------------------------------------------------
// Clone-and-version-bump
// ---------------------------------------------------------------------------

type CloneTarget =
  | { kind: "subscription"; subId: string }
  | { kind: "iap"; iapId: string };

function cloneBasePath(appId: string, target: CloneTarget): string {
  return target.kind === "subscription"
    ? `/apps/${appId}/subscriptions/${target.subId}`
    : `/apps/${appId}/iaps/${target.iapId}`;
}

export function useClonePreview(appId: string, target: CloneTarget | null) {
  return useQuery({
    queryKey: [
      "clone-preview",
      appId,
      target?.kind ?? "",
      target?.kind === "subscription" ? target.subId : target?.kind === "iap" ? target.iapId : "",
    ],
    queryFn: async (): Promise<ClonePreviewResponse> => {
      if (!target) throw new Error("no target");
      const response = await api.get<ClonePreviewResponse>(
        `${cloneBasePath(appId, target)}/clone/preview`,
      );
      return response.data;
    },
    enabled: !!target,
    staleTime: 30_000,
  });
}

export function useCloneSubOrIAP() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      appId: string;
      target: CloneTarget;
      body: CloneRequest;
    }): Promise<CloneOperationOut> => {
      const response = await api.post<CloneOperationOut>(
        `${cloneBasePath(params.appId, params.target)}/clone`,
        params.body,
      );
      return response.data;
    },
    onSuccess: (data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.subscriptions(variables.appId),
      });
      queryClient.invalidateQueries({
        queryKey: queryKeys.iaps(variables.appId),
      });
      const failedSteps = failedStepCount(data);
      if (data.status === "done") {
        notifications.show({
          title: "Clone complete",
          message: `New product ${data.target_product_id} created.`,
          color: "green",
        });
      } else if (data.status === "partial" && failedSteps === 0) {
        notifications.show({
          title: "New product created, swap not finished yet",
          message: unfinishedSummary(data),
          color: "yellow",
        });
      } else if (data.status === "partial") {
        notifications.show({
          title: "Clone partially completed",
          message: `${failedSteps} step(s) did not complete. Use Retry to finish them.`,
          color: "yellow",
        });
      } else {
        notifications.show({
          title: "Clone failed",
          message: data.error_log?.[0] ?? "See operation log for details.",
          color: "red",
        });
      }
    },
    onError: errorToast(
      "No result from the clone",
      "The server did not answer properly. The clone may still be running.",
    ),
    // Also after an error: the clone may be running, or done, although its answer was lost.
    onSettled: (_data, _error, variables) =>
      queryClient.invalidateQueries({
        queryKey: queryKeys.cloneOperations(variables.appId),
      }),
  });
}

export function useCloneOperation(appId: string, opId: number | null) {
  return useQuery({
    queryKey: queryKeys.cloneOperation(appId, opId ?? 0),
    queryFn: async (): Promise<CloneOperationOut> => {
      const response = await api.get<CloneOperationOut>(
        `/apps/${appId}/clone-operations/${opId}`,
      );
      return response.data;
    },
    enabled: !!appId && opId != null,
  });
}

export function useCloneOperations(appId: string) {
  return useQuery({
    queryKey: queryKeys.cloneOperations(appId),
    queryFn: async (): Promise<CloneOperationOut[]> => {
      const response = await api.get<CloneOperationOut[]>(
        `/apps/${appId}/clone-operations`,
      );
      return response.data;
    },
    enabled: !!appId,
  });
}

export function useRetryCloneOperation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      appId: string;
      opId: number;
    }): Promise<CloneOperationOut> => {
      const response = await api.post<CloneOperationOut>(
        `/apps/${params.appId}/clone-operations/${params.opId}/retry`,
      );
      return response.data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.cloneOperation(variables.appId, variables.opId),
      });
    },
    onError: errorToast(
      "No result from the retry",
      "The server did not answer properly. The retry may still be running.",
    ),
    onSettled: (_data, _error, variables) =>
      queryClient.invalidateQueries({
        queryKey: queryKeys.cloneOperations(variables.appId),
      }),
  });
}

// ---------------------------------------------------------------------------
// RevenueCat
// ---------------------------------------------------------------------------

export function useRevenueCatCredential(appId: string) {
  return useQuery({
    queryKey: queryKeys.rcCredential(appId),
    queryFn: async (): Promise<RevenueCatCredentialResponse | null> => {
      const response = await api.get<RevenueCatCredentialResponse | null>(
        `/apps/${appId}/revenuecat/credential`,
      );
      return response.data;
    },
    enabled: !!appId,
  });
}

export function useSaveRevenueCatCredential() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      appId: string;
      body: RevenueCatCredentialCreate;
    }): Promise<RevenueCatCredentialResponse> => {
      const response = await api.post<RevenueCatCredentialResponse>(
        `/apps/${params.appId}/revenuecat/credential`,
        params.body,
      );
      return response.data;
    },
    onSuccess: (data, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.app(variables.appId),
      });
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcApps(variables.appId),
      });
      notifications.show({
        title: "RevenueCat connected",
        message: "Saved RevenueCat credentials.",
        color: "green",
      });
      return storeSaved(
        queryClient,
        queryKeys.rcCredential(variables.appId),
        data,
      );
    },
    onError: () => {
      notifications.show({
        title: "Save failed",
        message: "Could not save RevenueCat credentials.",
        color: "red",
      });
    },
  });
}

export function useDeleteRevenueCatCredential() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: { appId: string }): Promise<void> => {
      await api.delete(`/apps/${params.appId}/revenuecat/credential`);
    },
    onSuccess: (_data, variables) =>
      storeSaved(queryClient, queryKeys.rcCredential(variables.appId), null),
  });
}

export function useTestRevenueCatCredential() {
  return useMutation({
    mutationFn: async (params: {
      appId: string;
    }): Promise<RCConnectionTestResponse> => {
      const response = await api.post<RCConnectionTestResponse>(
        `/apps/${params.appId}/revenuecat/credential/test`,
      );
      return response.data;
    },
  });
}

export function useRevenueCatApps(appId: string) {
  return useQuery({
    queryKey: queryKeys.rcApps(appId),
    queryFn: async (): Promise<Array<{ id: string; name?: string; type?: string }>> => {
      const response = await api.get<Array<{ id: string; name?: string; type?: string }>>(
        `/apps/${appId}/revenuecat/apps`,
      );
      return response.data;
    },
    enabled: !!appId,
  });
}

export function useRevenueCatProducts(
  appId: string,
  storeIdentifier?: string,
) {
  return useQuery({
    queryKey: [...queryKeys.rcProducts(appId), storeIdentifier ?? ""],
    queryFn: async (): Promise<RCProduct[]> => {
      const response = await api.get<RCProduct[]>(
        `/apps/${appId}/revenuecat/products`,
        { params: storeIdentifier ? { store_identifier: storeIdentifier } : undefined },
      );
      return response.data;
    },
    enabled: !!appId,
  });
}

export function useRevenueCatEntitlements(appId: string) {
  return useQuery({
    queryKey: queryKeys.rcEntitlements(appId),
    queryFn: async (): Promise<RCEntitlement[]> => {
      const response = await api.get<RCEntitlement[]>(
        `/apps/${appId}/revenuecat/entitlements`,
      );
      return response.data;
    },
    enabled: !!appId,
  });
}

export function useCreateRCEntitlement() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      appId: string;
      lookup_key: string;
      display_name: string;
    }) => {
      const response = await api.post(
        `/apps/${params.appId}/revenuecat/entitlements`,
        {
          lookup_key: params.lookup_key,
          display_name: params.display_name,
        },
      );
      return response.data;
    },
    onSuccess: (_d, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcEntitlements(variables.appId),
      });
    },
    onError: errorToast(
      "Failed to create entitlement",
      "Could not create the entitlement.",
    ),
  });
}

export function useUpdateRCEntitlement() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      appId: string;
      entitlementId: string;
      display_name: string;
    }) => {
      const response = await api.patch(
        `/apps/${params.appId}/revenuecat/entitlements/${params.entitlementId}`,
        { display_name: params.display_name },
      );
      return response.data;
    },
    onSuccess: (_d, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcEntitlements(variables.appId),
      });
    },
    onError: errorToast(
      "Failed to update entitlement",
      "Could not update the entitlement.",
    ),
  });
}

export function useArchiveRCEntitlement() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: { appId: string; entitlementId: string }) => {
      const response = await api.delete(
        `/apps/${params.appId}/revenuecat/entitlements/${params.entitlementId}`,
      );
      return response.data;
    },
    onSuccess: (_d, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcEntitlements(variables.appId),
      });
    },
    onError: errorToast(
      "Failed to archive entitlement",
      "Could not archive the entitlement.",
    ),
  });
}

export function useAttachProductsToEntitlement() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      appId: string;
      entitlementId: string;
      product_ids: string[];
    }) => {
      const response = await api.post(
        `/apps/${params.appId}/revenuecat/entitlements/${params.entitlementId}/attach`,
        { product_ids: params.product_ids },
      );
      return response.data;
    },
    onSuccess: (_d, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcEntitlements(variables.appId),
      });
    },
    onError: errorToast(
      "Failed to attach products",
      "Could not attach products to the entitlement.",
    ),
  });
}

export function useDetachProductsFromEntitlement() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      appId: string;
      entitlementId: string;
      product_ids: string[];
    }) => {
      const response = await api.post(
        `/apps/${params.appId}/revenuecat/entitlements/${params.entitlementId}/detach`,
        { product_ids: params.product_ids },
      );
      return response.data;
    },
    onSuccess: (_d, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcEntitlements(variables.appId),
      });
    },
    onError: errorToast(
      "Failed to detach products",
      "Could not detach products from the entitlement.",
    ),
  });
}

export function useRevenueCatOfferings(appId: string) {
  return useQuery({
    queryKey: queryKeys.rcOfferings(appId),
    queryFn: async (): Promise<RCOffering[]> => {
      const response = await api.get<RCOffering[]>(
        `/apps/${appId}/revenuecat/offerings`,
      );
      return response.data;
    },
    enabled: !!appId,
  });
}

export function useCreateRCOffering() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      appId: string;
      lookup_key: string;
      display_name: string;
      is_current?: boolean;
      metadata?: Record<string, unknown>;
    }) => {
      const response = await api.post<RCOffering>(
        `/apps/${params.appId}/revenuecat/offerings`,
        {
          lookup_key: params.lookup_key,
          display_name: params.display_name,
          is_current: params.is_current ?? false,
          metadata: params.metadata,
        },
      );
      return response.data;
    },
    onSuccess: (offering, variables) => {
      if (offering.make_current_error) {
        notifications.show({
          title: "Offering created, but not current",
          message: "RevenueCat did not make it the current offering. Try Make current again.",
          color: "yellow",
        });
      }
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcOfferings(variables.appId),
      });
    },
    onError: errorToast(
      "Failed to create offering",
      "Could not create the offering.",
    ),
  });
}

export function useUpdateRCOffering() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      appId: string;
      offeringId: string;
      display_name?: string;
      is_current?: boolean;
      metadata?: Record<string, unknown>;
    }) => {
      const response = await api.patch(
        `/apps/${params.appId}/revenuecat/offerings/${params.offeringId}`,
        {
          display_name: params.display_name,
          is_current: params.is_current,
          metadata: params.metadata,
        },
      );
      return response.data;
    },
    onSuccess: (_d, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcOfferings(variables.appId),
      });
    },
    onError: errorToast(
      "Failed to update offering",
      "Could not update the offering.",
    ),
  });
}

export function useArchiveRCOffering() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: { appId: string; offeringId: string }) => {
      const response = await api.delete(
        `/apps/${params.appId}/revenuecat/offerings/${params.offeringId}`,
      );
      return response.data;
    },
    onSuccess: (_d, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcOfferings(variables.appId),
      });
    },
    onError: errorToast(
      "Failed to archive offering",
      "Could not archive the offering.",
    ),
  });
}

export function useRevenueCatPackages(appId: string, offeringId: string) {
  return useQuery({
    queryKey: queryKeys.rcPackages(appId, offeringId),
    queryFn: async (): Promise<RCPackage[]> => {
      const response = await api.get<RCPackage[]>(
        `/apps/${appId}/revenuecat/offerings/${offeringId}/packages`,
      );
      return response.data;
    },
    enabled: !!appId && !!offeringId,
  });
}

export function useCreateRCPackage() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      appId: string;
      offeringId: string;
      lookup_key: string;
      display_name: string;
      position?: number;
    }) => {
      const response = await api.post(
        `/apps/${params.appId}/revenuecat/offerings/${params.offeringId}/packages`,
        {
          lookup_key: params.lookup_key,
          display_name: params.display_name,
          position: params.position,
        },
      );
      return response.data;
    },
    onSuccess: (_d, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcPackages(variables.appId, variables.offeringId),
      });
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcOfferings(variables.appId),
      });
    },
    onError: errorToast(
      "Failed to create package",
      "Could not create the package.",
    ),
  });
}

export function useDeleteRCPackage() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      appId: string;
      offeringId: string;
      packageId: string;
    }) => {
      const response = await api.delete(
        `/apps/${params.appId}/revenuecat/offerings/${params.offeringId}/packages/${params.packageId}`,
      );
      return response.data;
    },
    onSuccess: (_d, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcPackages(variables.appId, variables.offeringId),
      });
    },
    onError: errorToast(
      "Failed to delete package",
      "Could not delete the package.",
    ),
  });
}

export function useAttachProductsToPackage() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      appId: string;
      offeringId: string;
      packageId: string;
      product_ids: string[];
    }) => {
      const response = await api.post(
        `/apps/${params.appId}/revenuecat/offerings/${params.offeringId}/packages/${params.packageId}/attach`,
        { product_ids: params.product_ids },
      );
      return response.data;
    },
    onSuccess: (_d, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcPackages(variables.appId, variables.offeringId),
      });
    },
    onError: errorToast(
      "Failed to attach products",
      "Could not attach products to the package.",
    ),
  });
}

export function useDetachProductsFromPackage() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      appId: string;
      offeringId: string;
      packageId: string;
      product_ids: string[];
    }) => {
      const response = await api.post(
        `/apps/${params.appId}/revenuecat/offerings/${params.offeringId}/packages/${params.packageId}/detach`,
        { product_ids: params.product_ids },
      );
      return response.data;
    },
    onSuccess: (_d, variables) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.rcPackages(variables.appId, variables.offeringId),
      });
    },
    onError: errorToast(
      "Failed to detach products",
      "Could not detach products from the package.",
    ),
  });
}

// ---- Reviews ----

interface ReviewListFilters {
  territory?: string;
  rating?: number;
  has_response?: boolean;
}

export function useReviews(appId: number, filters: ReviewListFilters = {}) {
  return useQuery({
    queryKey: queryKeys.reviews(appId, filters),
    queryFn: async () => {
      const response = await api.get<ReviewListOut>(
        `/apps/${appId}/reviews`,
        {
          params: {
            territory: filters.territory || undefined,
            rating: filters.rating || undefined,
            has_response:
              typeof filters.has_response === "boolean"
                ? filters.has_response
                : undefined,
            limit: 100,
          },
        },
      );
      return response.data;
    },
    enabled: appId > 0,
    staleTime: 60_000,
  });
}

export function useReview(appId: number, reviewId: string | null) {
  return useQuery({
    queryKey: queryKeys.review(appId, reviewId ?? ""),
    queryFn: async () => {
      const response = await api.get<ReviewOut>(
        `/apps/${appId}/reviews/${reviewId}`,
      );
      return response.data;
    },
    enabled: appId > 0 && !!reviewId,
  });
}

const replyMutationKey = (appId: number) => ["review-reply", appId] as const;

/** Also true for a request started before the drawer was closed and opened again. */
export function useReplyPending(appId: number, reviewId: string): boolean {
  return (
    useIsMutating({
      mutationKey: replyMutationKey(appId),
      predicate: ({ state }) =>
        (state.variables as { reviewId: string } | undefined)?.reviewId ===
        reviewId,
    }) > 0
  );
}

async function storeReply(
  queryClient: ReturnType<typeof useQueryClient>,
  appId: number,
  reviewId: string,
  response: ReviewResponseOut | null,
): Promise<void> {
  queryClient.invalidateQueries({ queryKey: ["reviews", appId] });
  const key = queryKeys.review(appId, reviewId);
  const review = queryClient.getQueryData<ReviewOut>(key);
  if (review) await storeSaved(queryClient, key, { ...review, response });
}

export function useDraftReply(appId: number) {
  return useMutation({
    mutationFn: async ({
      reviewId,
      tone,
      theme,
    }: {
      reviewId: string;
      tone: ReplyTone;
      theme?: ReviewTheme | null;
    }): Promise<DraftReplyOut> => {
      const body: DraftReplyIn = { tone, theme };
      const response = await api.post<DraftReplyOut>(
        `/apps/${appId}/reviews/${reviewId}/draft`,
        body,
      );
      return response.data;
    },
    onError: errorToast(
      "Draft failed",
      "Could not generate a draft reply. Check ANTHROPIC_API_KEY.",
    ),
  });
}

export function useTranslateReview(appId: number) {
  return useMutation({
    mutationFn: async ({
      reviewId,
      target_locale,
    }: {
      reviewId: string;
      target_locale: string;
    }): Promise<TranslateReviewOut> => {
      const body: TranslateReviewIn = { target_locale };
      const response = await api.post<TranslateReviewOut>(
        `/apps/${appId}/reviews/${reviewId}/translate`,
        body,
      );
      return response.data;
    },
    onError: errorToast("Translation failed", "Could not translate review."),
  });
}

export function useCreateReply(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: replyMutationKey(appId),
    mutationFn: async ({
      reviewId,
      body,
    }: {
      reviewId: string;
      body: string;
    }): Promise<ReviewResponseOut> => {
      const payload: ReplyIn = { body };
      const response = await api.post<ReviewResponseOut>(
        `/apps/${appId}/reviews/${reviewId}/respond`,
        payload,
      );
      return response.data;
    },
    onSuccess: (response, { reviewId }) => {
      notifications.show({
        title: "Reply posted",
        message: "Your reply is live in App Store Connect.",
        color: "green",
      });
      return storeReply(queryClient, appId, reviewId, response);
    },
    onError: (error, { reviewId }) => {
      errorToast("Post failed", "Could not post the reply.")(error);
      // The review may have a reply by now: written elsewhere, or this one with its answer lost.
      queryClient.invalidateQueries({ queryKey: ["reviews", appId] });
      return queryClient.invalidateQueries({
        queryKey: queryKeys.review(appId, reviewId),
      });
    },
  });
}

export function useUpdateReply(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: replyMutationKey(appId),
    mutationFn: async ({
      reviewId,
      responseId,
      body,
    }: {
      reviewId: string;
      responseId: string;
      body: string;
    }): Promise<ReviewResponseOut> => {
      const payload: ReplyIn = { body };
      const response = await api.patch<ReviewResponseOut>(
        `/apps/${appId}/reviews/${reviewId}/respond/${responseId}`,
        payload,
      );
      return response.data;
    },
    onSuccess: (response, { reviewId }) => {
      notifications.show({
        title: "Reply updated",
        message: "Your edit is live.",
        color: "green",
      });
      return storeReply(queryClient, appId, reviewId, response);
    },
    onError: errorToast("Update failed", "Could not update the reply."),
  });
}

export function useDeleteReply(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: replyMutationKey(appId),
    mutationFn: async ({
      reviewId,
      responseId,
    }: {
      reviewId: string;
      responseId: string;
    }): Promise<void> => {
      await api.delete(
        `/apps/${appId}/reviews/${reviewId}/respond/${responseId}`,
      );
    },
    onSuccess: (_data, { reviewId }) => {
      notifications.show({
        title: "Reply removed",
        message: "Reply deleted from App Store Connect.",
        color: "green",
      });
      return storeReply(queryClient, appId, reviewId, null);
    },
    onError: errorToast("Delete failed", "Could not delete the reply."),
  });
}

// ---- Keyword Visibility Tracker ----

export function useVisibilityWatches(appId: number) {
  return useQuery({
    queryKey: queryKeys.visibilityWatches(appId),
    queryFn: async () => {
      const response = await api.get<VisibilityWatchListOut>(
        `/apps/${appId}/visibility/watches`,
      );
      return response.data;
    },
    enabled: appId > 0,
  });
}

export function useVisibilitySnapshots(
  appId: number,
  watchId: number,
  days = 30,
) {
  return useQuery({
    queryKey: queryKeys.visibilitySnapshots(appId, watchId),
    queryFn: async () => {
      const response = await api.get<VisibilitySnapshotListOut>(
        `/apps/${appId}/visibility/watches/${watchId}/snapshots`,
        { params: { days } },
      );
      return response.data;
    },
    enabled: appId > 0 && watchId > 0,
  });
}

export function useVisibilitySov(appId: number, days = 30) {
  return useQuery({
    queryKey: queryKeys.visibilitySov(appId, days),
    queryFn: async () => {
      const response = await api.get<FullSovOut>(
        `/apps/${appId}/visibility/sov`,
        { params: { days } },
      );
      return response.data;
    },
    enabled: appId > 0,
  });
}

// ---- Growth recommendations ----

export function useGrowthRecommendations(appId: number) {
  return useQuery({
    queryKey: queryKeys.growthRecommendations(appId),
    queryFn: async () => {
      const response = await api.get<GrowthRecommendationsOut>(
        `/apps/${appId}/growth/recommendations`,
      );
      return response.data;
    },
    enabled: appId > 0,
    staleTime: 5 * 60 * 1000,
  });
}

function invalidateVisibility(
  queryClient: ReturnType<typeof useQueryClient>,
  appId: number,
): void {
  queryClient.invalidateQueries({
    queryKey: queryKeys.visibilityWatches(appId),
  });
  queryClient.invalidateQueries({ queryKey: ["visibility-snapshots", appId] });
  queryClient.invalidateQueries({ queryKey: ["visibility-sov", appId] });
}

export function useAddVisibilityWatch(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: VisibilityWatchCreate) => {
      const response = await api.post(
        `/apps/${appId}/visibility/watches`,
        body,
      );
      return response.data;
    },
    onSuccess: () => {
      invalidateVisibility(queryClient, appId);
      notifications.show({
        title: "Watch added",
        message: "Tracking visibility for this keyword.",
        color: "green",
      });
    },
    onError: errorToast("Could not add", "Failed to add watch."),
  });
}

export function useDeleteVisibilityWatch(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (watchId: number) => {
      await api.delete(`/apps/${appId}/visibility/watches/${watchId}`);
    },
    onSuccess: () => {
      invalidateVisibility(queryClient, appId);
    },
    onError: errorToast("Delete failed", "Could not remove watch."),
  });
}

export function usePollVisibilityWatch(appId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (watchId: number): Promise<VisibilitySnapshotOut> => {
      const response = await api.post<VisibilitySnapshotOut>(
        `/apps/${appId}/visibility/watches/${watchId}/poll`,
      );
      return response.data;
    },
    onSuccess: () => {
      invalidateVisibility(queryClient, appId);
      notifications.show({
        title: "Snapshot recorded",
        message: "iTunes search captured.",
        color: "green",
      });
    },
    onError: errorToast("Poll failed", "Could not poll iTunes."),
  });
}

// On-demand export: a click-triggered live iTunes lookup, so a mutation (not a
// query) keeps it from auto-running on page load. Returns the enriched rows for
// the caller to turn into a CSV download.
export function useExportCompetitorSites(appId: number) {
  return useMutation({
    mutationFn: async (
      watchId?: number,
    ): Promise<CompetitorSiteOut[]> => {
      const response = await api.get<CompetitorSitesOut>(
        `/apps/${appId}/visibility/competitors`,
        watchId != null ? { params: { watch_id: watchId } } : undefined,
      );
      return response.data.items;
    },
    onError: errorToast("Export failed", "Could not collect competitor sites."),
  });
}

// ---- ASO Check ----

export function useAsoCheck(appId: number) {
  return useQuery({
    queryKey: ["aso-check", appId] as const,
    queryFn: async () => {
      const response = await api.get<import("@/types").AsoCheckOut>(
        `/apps/${appId}/aso-check`,
      );
      return response.data;
    },
    enabled: appId > 0,
    staleTime: 60_000,
  });
}

export function useVisibilityAnomalies(
  appId: number,
  days = 14,
  minDelta = 5,
) {
  return useQuery({
    queryKey: ["visibility-anomalies", appId, days, minDelta] as const,
    queryFn: async () => {
      const response = await api.get<import("@/types").AnomaliesOut>(
        `/apps/${appId}/visibility/anomalies`,
        { params: { days, min_delta: minDelta } },
      );
      return response.data;
    },
    enabled: appId > 0,
  });
}

// ---- App Clash ----

export function useAppClash(appId: number, country = "us") {
  return useQuery({
    queryKey: ["app-clash", appId, country] as const,
    queryFn: async () => {
      const response = await api.get<import("@/types").AppClashOut>(
        `/apps/${appId}/clash`,
        { params: { country } },
      );
      return response.data;
    },
    enabled: appId > 0,
    // Every attempt is a live iTunes call, and a refusal outlasts a quick retry.
    retry: false,
    staleTime: 5 * 60_000,
  });
}

// ---- Personal Access Tokens (MCP auth) ----

export type PATListItem = {
  id: number;
  name: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
};

export type PATCreateResponse = PATListItem & { token: string };

const patKey = ["personal-access-tokens"] as const;

export function usePersonalAccessTokens() {
  return useQuery({
    queryKey: patKey,
    queryFn: async () => {
      const response = await api.get<PATListItem[]>("/auth/tokens");
      return response.data;
    },
  });
}

export function useCreatePersonalAccessToken() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (name: string) => {
      const response = await api.post<PATCreateResponse>("/auth/tokens", {
        name,
      });
      return response.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: patKey });
    },
    onError: () => {
      notifications.show({
        title: "Failed to issue token",
        message: "Could not create the personal access token.",
        color: "red",
      });
    },
  });
}

export function useRevokePersonalAccessToken() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await api.delete(`/auth/tokens/${id}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: patKey });
      notifications.show({
        title: "Token revoked",
        message: "The token can no longer authenticate.",
        color: "green",
      });
    },
    onError: () => {
      notifications.show({
        title: "Revoke failed",
        message: "Could not revoke the token.",
        color: "red",
      });
    },
  });
}

// ============================================================================
// Apple Search Ads (ASA)
// ============================================================================

export type ASACredentialOut = {
  id: number;
  name: string;
  key_id: string;
  last_synced_at: string | null;
  created_at: string;
  updated_at: string;
};

export type ASATestResult = {
  ok: boolean;
  orgs_visible: number;
  detail: string | null;
};

export type ASAOrgOut = {
  id: number;
  credential_id: number;
  asa_org_id: number;
  name: string;
  currency: string;
  timezone: string;
  role: string | null;
};

export type ASACampaignOut = {
  id: number;
  org_id: number;
  asa_campaign_id: number;
  app_id: number | null;
  app_adam_id: string;
  name: string;
  status: string;
  supply_sources: unknown[] | null;
  daily_budget_amount: string | null;
  daily_budget_currency: string | null;
  storefronts: unknown[] | null;
  archived_at: string | null;
};

export type ASAAdGroupOut = {
  id: number;
  campaign_id: number;
  asa_ad_group_id: number;
  name: string;
  status: string;
  default_bid_amount: string | null;
  default_bid_currency: string | null;
  age_range: Record<string, unknown> | null;
  gender: string | null;
  device_class: string | null;
  archived_at: string | null;
};

export type ASAKeywordOut = {
  id: number;
  ad_group_id: number;
  asa_keyword_id: number;
  text: string;
  match_type: "BROAD" | "EXACT";
  bid_amount: string | null;
  bid_currency: string | null;
  status: string;
  archived_at: string | null;
};

export type ASANegativeKeywordOut = {
  id: number;
  campaign_id: number | null;
  ad_group_id: number | null;
  asa_negative_keyword_id: number;
  text: string;
  match_type: "BROAD" | "EXACT";
  scope: "CAMPAIGN" | "AD_GROUP";
};

export type PaidOrganicJoinRow = {
  term: string;
  organic_rank: number | null;
  paid_impressions_30d: number;
  paid_taps_30d: number;
  paid_installs_30d: number;
  paid_spend_30d: string;
  paid_spend_currency: string | null;
};

export type ASAPerformanceReportRow = {
  dim_kind: "CAMPAIGN" | "AD_GROUP" | "KEYWORD" | "SEARCH_TERM";
  dim_id: number;
  app_adam_id: string;
  date: string;
  storefront: string | null;
  impressions: number;
  taps: number;
  installs: number;
  new_downloads: number;
  redownloads: number;
  spend_amount: string;
  spend_currency: string;
  avg_cpa_amount: string | null;
  avg_cpt_amount: string | null;
  ttr: string | null;
  conversion_rate: string | null;
};

export type ASAPerformanceReportOut = {
  grain: "CAMPAIGN" | "AD_GROUP" | "KEYWORD";
  time_range: { start: string; end: string };
  rows: ASAPerformanceReportRow[];
};

export type ASASearchTermReportRow = {
  search_term_id: number;
  text: string;
  match_type: string;
  ad_group_id: number;
  impressions: number;
  taps: number;
  installs: number;
  // Decimal serialized as a string (matches paid_spend_30d convention).
  spend: string;
  spend_currency: string | null;
};

export type ASASearchTermReportOut = {
  time_range: { start: string; end: string };
  rows: ASASearchTermReportRow[];
};

export type ASASyncOperationOut = {
  id: number;
  credential_id: number;
  status: string;
  full_backfill: boolean;
  steps: Record<string, unknown>[];
  error_log: string[];
  started_at: string | null;
  completed_at: string | null;
};

export type ASAOrganicCandidate = {
  text: string;
  taps: number;
  installs: number;
};

export type ASANegativeCandidate = {
  search_term_id: number;
  text: string;
  ad_group_id: number;
  // Decimal fields serialized as strings by the backend.
  spend: string;
  spend_currency: string;
  taps: number;
  installs: number;
  conversion_rate: string;
};

const asaCredKey = ["asa", "credentials"] as const;
const asaOrgsKey = (cid: number) => ["asa", "orgs", cid] as const;
const asaCampaignsKey = (appId: number, status?: string) =>
  ["asa", "campaigns", appId, status ?? null] as const;
const asaAdGroupsKey = (appId: number, cid: number) =>
  ["asa", "ad-groups", appId, cid] as const;
const asaAdGroupKeywordsKey = (appId: number, agid: number) =>
  ["asa", "ad-group-keywords", appId, agid] as const;
const asaNegKey = (
  appId: number,
  scope: "CAMPAIGN" | "AD_GROUP",
  scopeId: number,
) => ["asa", "negatives", appId, scope, scopeId] as const;
const asaPaidJoinKey = (appId: number, days: number) =>
  ["asa", "paid-organic-join", appId, days] as const;
const asaSearchTermsKey = (
  appId: number,
  days: number,
  agid?: number,
  minImp?: number,
) =>
  ["asa", "search-terms", appId, days, agid ?? null, minImp ?? null] as const;
const asaPerfKey = (
  appId: number,
  grain: string,
  days: number,
  storefront?: string,
) => ["asa", "performance", appId, grain, days, storefront ?? null] as const;
const asaOrganicCandidatesKey = (
  appId: number,
  days: number,
  minTaps: number,
) => ["asa", "organic-candidates", appId, days, minTaps] as const;
const asaNegativeCandidatesKey = (
  appId: number,
  days: number,
  minSpend: number,
  maxConv: number,
) =>
  [
    "asa",
    "negative-candidates",
    appId,
    days,
    minSpend,
    maxConv,
  ] as const;

export function useASACredentials() {
  return useQuery({
    queryKey: asaCredKey,
    queryFn: async () =>
      (await api.get<ASACredentialOut[]>("/asa/credentials")).data,
  });
}

export function useCreateASACredential() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: {
      name: string;
      client_id: string;
      team_id: string;
      key_id: string;
      private_key_pem: string;
    }) => (await api.post<ASACredentialOut>("/asa/credentials", body)).data,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: asaCredKey });
      notifications.show({
        title: "ASA credential added",
        message: "Validated against Apple. Run a sync to populate data.",
        color: "green",
      });
    },
    onError: errorToast(
      "ASA credential rejected",
      "Could not add the credential.",
    ),
  });
}

export function useDeleteASACredential() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await api.delete(`/asa/credentials/${id}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: asaCredKey });
    },
  });
}

export function useTestASACredential() {
  return useMutation({
    mutationFn: async (id: number) =>
      (await api.post<ASATestResult>(`/asa/credentials/${id}/test`)).data,
  });
}

export function useASASync() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { credential_id: number; full?: boolean }) =>
      (
        await api.post<ASASyncOperationOut>(
          `/asa/credentials/${vars.credential_id}/sync`,
          null,
          { params: { full: vars.full ?? false } },
        )
      ).data,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["asa"] });
      notifications.show({
        title: "ASA sync complete",
        message: "Data refreshed.",
        color: "green",
      });
    },
    onError: () =>
      notifications.show({
        title: "ASA sync failed",
        message: "Check the credential and try again.",
        color: "red",
      }),
  });
}

export function useASAOrgs(credentialId: number) {
  return useQuery({
    queryKey: asaOrgsKey(credentialId),
    queryFn: async () =>
      (await api.get<ASAOrgOut[]>(`/asa/credentials/${credentialId}/orgs`))
        .data,
    enabled: credentialId > 0,
  });
}

export function useASACampaigns(appId: number, status?: string) {
  return useQuery({
    queryKey: asaCampaignsKey(appId, status),
    queryFn: async () =>
      (
        await api.get<ASACampaignOut[]>(`/apps/${appId}/asa/campaigns`, {
          params: status ? { status } : undefined,
        })
      ).data,
    enabled: appId > 0,
  });
}

export function useASAAdGroups(appId: number, campaignId: number) {
  return useQuery({
    queryKey: asaAdGroupsKey(appId, campaignId),
    queryFn: async () =>
      (
        await api.get<ASAAdGroupOut[]>(
          `/apps/${appId}/asa/campaigns/${campaignId}/ad-groups`,
        )
      ).data,
    enabled: appId > 0 && campaignId > 0,
  });
}

export function useASAAdGroupKeywords(appId: number, adGroupId: number) {
  return useQuery({
    queryKey: asaAdGroupKeywordsKey(appId, adGroupId),
    queryFn: async () =>
      (
        await api.get<ASAKeywordOut[]>(
          `/apps/${appId}/asa/ad-groups/${adGroupId}/keywords`,
        )
      ).data,
    enabled: appId > 0 && adGroupId > 0,
  });
}

export function useASANegativeKeywords(
  appId: number,
  scope: "CAMPAIGN" | "AD_GROUP" | null,
  scopeId: number | null,
) {
  return useQuery({
    queryKey: asaNegKey(appId, scope ?? "CAMPAIGN", scopeId ?? 0),
    queryFn: async () =>
      (
        await api.get<ASANegativeKeywordOut[]>(
          `/apps/${appId}/asa/negative-keywords`,
          {
            params:
              scope === "CAMPAIGN"
                ? { campaign_id: scopeId }
                : { ad_group_id: scopeId },
          },
        )
      ).data,
    enabled: appId > 0 && scope !== null && (scopeId ?? 0) > 0,
  });
}

export function useAddNegativeKeywords() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: {
      app_id: number;
      body: {
        scope: "CAMPAIGN" | "AD_GROUP";
        scope_id: number;
        keywords: { text: string; match_type: "BROAD" | "EXACT" }[];
      };
    }) =>
      (
        await api.post<ASANegativeKeywordOut[]>(
          `/apps/${vars.app_id}/asa/negative-keywords`,
          vars.body,
        )
      ).data,
    onSuccess: (_d, v) => {
      queryClient.invalidateQueries({
        queryKey: ["asa", "negatives", v.app_id],
      });
      notifications.show({
        title: "Negatives added",
        message: `${v.body.keywords.length} negative${v.body.keywords.length === 1 ? "" : "s"} added.`,
        color: "green",
      });
    },
    onError: errorToast("Failed to add negatives", "Could not add negatives."),
  });
}

export function useRemoveNegativeKeyword() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { app_id: number; negative_id: number }) => {
      await api.delete(
        `/apps/${vars.app_id}/asa/negative-keywords/${vars.negative_id}`,
      );
    },
    onSuccess: (_d, v) => {
      queryClient.invalidateQueries({
        queryKey: ["asa", "negatives", v.app_id],
      });
    },
  });
}

export function usePaidOrganicJoin(appId: number, days = 30) {
  return useQuery({
    queryKey: asaPaidJoinKey(appId, days),
    queryFn: async () =>
      (
        await api.get<PaidOrganicJoinRow[]>(
          `/apps/${appId}/asa/keywords/paid-organic-join`,
          { params: { days } },
        )
      ).data,
    enabled: appId > 0,
  });
}

export function useASASearchTermReport(
  appId: number,
  days = 30,
  adGroupId?: number,
  minImpressions?: number,
) {
  return useQuery({
    queryKey: asaSearchTermsKey(appId, days, adGroupId, minImpressions),
    queryFn: async () =>
      (
        await api.get<ASASearchTermReportOut>(
          `/apps/${appId}/asa/search-terms`,
          {
            params: {
              days,
              ad_group_id: adGroupId,
              min_impressions: minImpressions,
            },
          },
        )
      ).data,
    enabled: appId > 0,
  });
}

export function useASAPerformanceReport(
  appId: number,
  grain: "CAMPAIGN" | "AD_GROUP" | "KEYWORD",
  days = 30,
  storefront?: string,
) {
  return useQuery({
    queryKey: asaPerfKey(appId, grain, days, storefront),
    queryFn: async () =>
      (
        await api.get<ASAPerformanceReportOut>(
          `/apps/${appId}/asa/performance`,
          { params: { grain, days, storefront } },
        )
      ).data,
    enabled: appId > 0,
  });
}

export function useASAOrganicCandidates(
  appId: number,
  days = 30,
  minTaps = 20,
) {
  return useQuery({
    queryKey: asaOrganicCandidatesKey(appId, days, minTaps),
    queryFn: async () =>
      (
        await api.get<ASAOrganicCandidate[]>(
          `/apps/${appId}/asa/insights/organic-candidates`,
          { params: { days, min_taps: minTaps } },
        )
      ).data,
    enabled: appId > 0,
  });
}

export function useASANegativeCandidates(
  appId: number,
  days = 30,
  minSpend = 10,
  maxConvRate = 0.005,
) {
  return useQuery({
    queryKey: asaNegativeCandidatesKey(appId, days, minSpend, maxConvRate),
    queryFn: async () =>
      (
        await api.get<ASANegativeCandidate[]>(
          `/apps/${appId}/asa/insights/negative-candidates`,
          {
            params: {
              days,
              min_spend: minSpend,
              max_conv_rate: maxConvRate,
            },
          },
        )
      ).data,
    enabled: appId > 0,
  });
}
