import { useState, useCallback, useMemo } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import {
  Container,
  Title,
  Text,
  Tabs,
  Paper,
  Stack,
  Skeleton,
  Select,
  Group,
  Badge,
  SegmentedControl,
} from "@mantine/core";
import {
  IconCoin,
  IconCoins,
  IconLanguage,
  IconReceipt,
  IconRefresh,
  IconCheck,
  IconPlus,
  IconPencil,
  IconLanguageHiragana,
  IconGift,
  IconCopy,
} from "@tabler/icons-react";
import { ActionIcon, Button, Tooltip } from "@mantine/core";
import QueryError, { NOT_LOADED } from "@/components/QueryError";
import SubscriptionGroupFormModal from "@/components/pricing/SubscriptionGroupFormModal";
import GroupLocalizationsModal from "@/components/pricing/GroupLocalizationsModal";
import SubscriptionFormModal from "@/components/pricing/SubscriptionFormModal";
import IntroOffersModal from "@/components/pricing/IntroOffersModal";
import CloneVersionBumpModal from "@/components/pricing/CloneVersionBumpModal";
import {
  useApp,
  useSubscriptions,
  useSubscriptionPrices,
  usePreviewPrices,
  useApplyPrices,
  useSyncSubscriptionPrices,
  useSyncPricePoints,
  usePricePointCacheStatus,
  useIAPs,
  useIAPPrices,
  usePreviewIAPPrices,
  useApplyIAPPrices,
  useSyncIAPPrices,
  useSyncIAPPricePoints,
  useIAPPricePointCacheStatus,
  useResolveIAPPrice,
  useTerritories,
  useSubscriptionLocalizations,
  useSaveProductTexts,
  useIAPLocalizations,
  useSubscriptionScreenshot,
  useUploadSubscriptionScreenshot,
  useIAPScreenshot,
  useUploadIAPScreenshot,
  useResolvePrice,
  useIntroOffers,
  useSubscriptionAvailability,
} from "@/lib/hooks";
import PriceGrid from "@/components/pricing/PriceGrid";
import PriceMultiplierPanel from "@/components/pricing/PriceMultiplierPanel";
import ExportImportButtons from "@/components/pricing/ExportImportButtons";
import LocalizationEditor from "@/components/pricing/LocalizationEditor";
import { useManualPrices } from "@/components/pricing/useManualPrices";
import { offerForce } from "@/lib/forceSkipped";
import ReviewScreenshotUpload from "@/components/pricing/ReviewScreenshotUpload";
import type {
  PriceApplyRequest,
  IntroOfferDuration,
  PricePreviewRequest,
  PricePreviewResponse,
  PricePreviewItem,
  PriceExportItem,
  PricePoint,
  Subscription,
  SubscriptionGroup,
  IAP,
  IAPPricePreviewResponse,
} from "@/types";

const MANUAL_PREVIEW_BASE: Omit<PricePreviewResponse, "items"> = {
  subscription_id: 0,
  subscription_name: "",
  index_type: "manual",
  base_price: 0,
};

const NO_ITEMS: never[] = [];

function toPanelPreview(
  items: PricePreviewItem[] | null,
  preview: Omit<PricePreviewResponse, "items"> | null,
): PricePreviewResponse | null {
  return items ? { ...MANUAL_PREVIEW_BASE, ...preview, items } : null;
}

function SubscriptionsTab({ appId }: { appId: string }) {
  // Selection lives in the URL (?group=X&sub=Y) so a refresh keeps the
  // user's place. ``replace: true`` avoids polluting browser history.
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedGroupId = searchParams.get("group");
  const selectedSubId = searchParams.get("sub");

  const setSelectedGroupId = useCallback(
    (value: string | null) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (value) next.set("group", value);
          else next.delete("group");
          // Group change resets the sub.
          next.delete("sub");
          return next;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  const setSelectedSubId = useCallback(
    (value: string | null) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (value) next.set("sub", value);
          else next.delete("sub");
          return next;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  const [preview, setPreview] = useState<PricePreviewResponse | null>(null);
  const [previewRequest, setPreviewRequest] = useState<PricePreviewRequest | null>(null);

  // Write-path modal state
  const [groupModalMode, setGroupModalMode] = useState<"create" | "edit" | null>(null);
  const [groupLocsOpen, setGroupLocsOpen] = useState(false);
  const [subModalMode, setSubModalMode] = useState<"create" | "edit" | null>(null);
  const [introOffersOpen, setIntroOffersOpen] = useState(false);
  const [cloneOpen, setCloneOpen] = useState(false);

  const groupsQuery = useSubscriptions(appId);
  const { data: groups, isLoading: groupsLoading } = groupsQuery;
  const { data: territories = [] } = useTerritories();
  const pricesQuery = useSubscriptionPrices(appId, selectedSubId ?? "");
  const { data: priceData, isLoading: pricesLoading } = pricesQuery;
  const previewMutation = usePreviewPrices();
  const { reset: cancelPreview } = previewMutation;
  // Without the reset, a preview still being calculated would arrive later, maybe on another product.
  const handleClearPreview = useCallback(() => {
    cancelPreview();
    setPreview(null);
    setPreviewRequest(null);
  }, [cancelPreview]);
  const applyMutation = useApplyPrices();
  const syncMutation = useSyncSubscriptionPrices();
  const syncPricePointsMutation = useSyncPricePoints();
  const resolveMutation = useResolvePrice();
  const { data: cacheStatus } = usePricePointCacheStatus(
    appId,
    selectedSubId ?? "",
  );
  const introOffersQuery = useIntroOffers(appId, selectedSubId ?? "");
  const { data: introOffers = [] } = introOffersQuery;
  const { data: subAvailability } = useSubscriptionAvailability(
    appId,
    selectedSubId ?? "",
  );
  const territoryNameMap = useMemo(
    () => new Map(territories.map((t) => [t.code, t.name])),
    [territories],
  );

  const groupOptions = useMemo(
    () =>
      (groups ?? []).map((g: SubscriptionGroup) => ({
        value: String(g.id),
        label: g.name,
      })),
    [groups],
  );

  const selectedGroup = useMemo(
    () =>
      groups?.find(
        (g: SubscriptionGroup) => String(g.id) === selectedGroupId,
      ) ?? null,
    [groups, selectedGroupId],
  );

  const subOptions = useMemo(
    () =>
      (selectedGroup?.subscriptions ?? []).map((s: Subscription) => ({
        value: String(s.id),
        label: `${s.name} (${s.product_id})`,
      })),
    [selectedGroup],
  );

  const handleGroupChange = useCallback(
    (value: string | null) => {
      setSelectedGroupId(value);
      handleClearPreview();
    },
    [setSelectedGroupId, handleClearPreview],
  );

  const handleSubChange = useCallback(
    (value: string | null) => {
      setSelectedSubId(value);
      handleClearPreview();
    },
    [setSelectedSubId, handleClearPreview],
  );

  const handlePreview = useCallback(
    (pAppId: string, pSubId: string, data: PricePreviewRequest) => {
      previewMutation.mutate(
        { appId: pAppId, subId: pSubId, data },
        {
          onSuccess: (result) => {
            setPreview(result);
            setPreviewRequest(data);
          },
        },
      );
    },
    [previewMutation],
  );

  const manual = useManualPrices({
    productId: selectedSubId,
    prices: priceData?.prices ?? NO_ITEMS,
    previewItems: preview?.items ?? NO_ITEMS,
    clearPreview: handleClearPreview,
    resolve: (territory_code, price) =>
      resolveMutation.mutateAsync({ appId, subId: selectedSubId ?? "", territory_code, price }),
  });
  const { mergedPreviewItems, discard, discardApplied } = manual;

  const handleApply = useCallback(
    (
      pAppId: string,
      pSubId: string,
      items: { territory_code: string; price_point_id: string; force?: boolean }[],
      introOffer?: { duration: IntroOfferDuration; number_of_periods: number } | null,
    ) => {
      const product = subOptions.find((o) => o.value === pSubId)?.label ?? "";
      const apply = (data: PriceApplyRequest) =>
        applyMutation.mutate(
          { appId: pAppId, subId: pSubId, data },
          {
            onSuccess: (result) => {
              discardApplied(pSubId);
              offerForce(product, result, data, apply);
            },
          },
        );
      apply({
        items,
        ...(introOffer ? { intro_offer: introOffer } : {}),
        source_config: previewRequest,
      });
    },
    [applyMutation, previewRequest, discardApplied, subOptions],
  );

  const panelPreview = useMemo(
    () => toPanelPreview(mergedPreviewItems, preview),
    [mergedPreviewItems, preview],
  );

  const selectedSub = useMemo(() => {
    if (!selectedGroup || !selectedSubId) return null;
    return (
      selectedGroup.subscriptions.find(
        (s: Subscription) => String(s.id) === selectedSubId,
      ) ?? null
    );
  }, [selectedGroup, selectedSubId]);

  const exportPrices: PriceExportItem[] = useMemo(
    () =>
      (priceData?.prices ?? []).map((p) => ({
        territory_code: p.territory_code,
        territory_name: p.territory_name,
        currency_code: p.currency_code,
        customer_price: p.customer_price,
        proceeds: p.proceeds,
      })),
    [priceData],
  );

  if (groupsLoading) {
    return (
      <Stack gap="md">
        <Skeleton height={40} width={300} />
        <Skeleton height={200} />
      </Stack>
    );
  }

  if (groupsQuery.isLoadingError) {
    return <QueryError query={groupsQuery} what="the subscriptions" />;
  }

  if (!groups || groups.length === 0) {
    return (
      <>
        <QueryError query={groupsQuery} what="the subscriptions" />
        <Paper withBorder p="xl" ta="center" radius="md">
          <Stack align="center" gap="md">
            <IconReceipt size={48} color="var(--mantine-color-dimmed)" />
            <Title order={4} c="dimmed">
              No subscriptions found
            </Title>
            <Text c="dimmed" size="sm" maw={400}>
              Sync your app data from App Store Connect, or create a new
              subscription group to get started.
            </Text>
            <Button
              leftSection={<IconPlus size={16} />}
              onClick={() => setGroupModalMode("create")}
            >
              New subscription group
            </Button>
          </Stack>
        </Paper>
        <SubscriptionGroupFormModal
          appId={appId}
          group={null}
          opened={groupModalMode === "create"}
          onClose={() => setGroupModalMode(null)}
        />
      </>
    );
  }

  return (
    <Stack gap="md">
      <QueryError query={groupsQuery} what="the subscriptions" />
      <Group align="flex-end">
        <Group grow align="flex-end" style={{ flex: 1, maxWidth: 600 }}>
          <Select
            label="Subscription Group"
            placeholder="Select a group..."
            data={groupOptions}
            value={selectedGroupId}
            onChange={handleGroupChange}
            size="sm"
          />
          <Select
            label="Subscription"
            placeholder="Select a subscription..."
            data={subOptions}
            value={selectedSubId}
            onChange={handleSubChange}
            disabled={!selectedGroupId}
            size="sm"
          />
        </Group>
        <Group gap={4}>
          <Tooltip label="New subscription group" withArrow>
            <ActionIcon
              variant="light"
              size="lg"
              onClick={() => setGroupModalMode("create")}
            >
              <IconPlus size={16} />
            </ActionIcon>
          </Tooltip>
          {selectedGroup && (
            <>
              <Tooltip label="Rename group" withArrow>
                <ActionIcon
                  variant="light"
                  size="lg"
                  onClick={() => setGroupModalMode("edit")}
                >
                  <IconPencil size={16} />
                </ActionIcon>
              </Tooltip>
              <Tooltip label="Group localizations" withArrow>
                <ActionIcon
                  variant="light"
                  size="lg"
                  onClick={() => setGroupLocsOpen(true)}
                >
                  <IconLanguageHiragana size={16} />
                </ActionIcon>
              </Tooltip>
              <Tooltip label="New subscription" withArrow>
                <ActionIcon
                  variant="light"
                  size="lg"
                  color="grape"
                  onClick={() => setSubModalMode("create")}
                >
                  <IconPlus size={16} />
                </ActionIcon>
              </Tooltip>
            </>
          )}
          {selectedSub && (
            <>
              <Tooltip label="Edit subscription" withArrow>
                <ActionIcon
                  variant="light"
                  size="lg"
                  onClick={() => setSubModalMode("edit")}
                >
                  <IconPencil size={16} />
                </ActionIcon>
              </Tooltip>
              <Tooltip label="Introductory offers" withArrow>
                <ActionIcon
                  variant="light"
                  size="lg"
                  color="teal"
                  onClick={() => setIntroOffersOpen(true)}
                >
                  <IconGift size={16} />
                </ActionIcon>
              </Tooltip>
              <Tooltip
                label="Clone & version-bump (recreate as _v2)"
                withArrow
              >
                <ActionIcon
                  variant="light"
                  size="lg"
                  color="orange"
                  onClick={() => setCloneOpen(true)}
                >
                  <IconCopy size={16} />
                </ActionIcon>
              </Tooltip>
            </>
          )}
        </Group>
        {selectedSubId && (
          <Group gap="xs">
            <Button
              variant="light"
              size="sm"
              leftSection={<IconRefresh size={16} />}
              loading={syncMutation.isPending}
              onClick={() =>
                syncMutation.mutate({ appId, subId: selectedSubId })
              }
            >
              Sync Prices
            </Button>
            <Tooltip
              label={
                cacheStatus?.synced_at
                  ? `Synced ${new Date(cacheStatus.synced_at).toLocaleDateString()}`
                  : "Not synced yet"
              }
              withArrow
            >
              <Button
                variant="light"
                size="sm"
                color={cacheStatus?.cached_territories ? "grape" : "orange"}
                leftSection={<IconCoins size={16} />}
                rightSection={
                  cacheStatus?.cached_territories ? (
                    <Badge
                      size="sm"
                      variant="filled"
                      color="grape"
                      circle
                      styles={{ root: { padding: 0, width: 20, height: 20, minWidth: 20 } }}
                    >
                      <IconCheck size={12} />
                    </Badge>
                  ) : null
                }
                loading={syncPricePointsMutation.isPending}
                onClick={() =>
                  syncPricePointsMutation.mutate({ appId, subId: selectedSubId })
                }
              >
                {cacheStatus?.cached_territories
                  ? `Price Tiers (${cacheStatus.cached_territories})`
                  : "Sync Price Tiers"}
              </Button>
            </Tooltip>
          </Group>
        )}
      </Group>

      {selectedSubId && (
        <>
          <PriceMultiplierPanel
            appId={appId}
            subId={selectedSubId}
            territories={territories}
            preview={panelPreview}
            forcedTerritories={manual.grid.forcedTerritories}
            onPreview={handlePreview}
            onApply={handleApply}
            onClearPreview={discard}
            isPreviewLoading={previewMutation.isPending}
            isApplyLoading={applyMutation.isPending}
            showIntroOffer
          />

          <Group justify="flex-end">
            <ExportImportButtons
              subscriptionName={selectedSub?.name ?? "Prices"}
              prices={exportPrices}
              onImport={manual.onImport}
              importDisabled={!priceData || applyMutation.isPending}
            />
          </Group>

          <QueryError query={pricesQuery} what="the prices" />
          <QueryError query={introOffersQuery} what="the introductory offers" />
          <PriceGrid
            prices={priceData?.prices ?? []}
            previewItems={mergedPreviewItems}
            isLoading={pricesLoading}
            {...manual.grid}
            noRecordsText={pricesQuery.isLoadingError ? NOT_LOADED : undefined}
            introOffers={introOffers}
            // Without the prices, every available country would be flagged "No price".
            availableTerritories={
              pricesQuery.isLoadingError ? undefined : subAvailability?.territories
            }
            territoryNameMap={territoryNameMap}
          />
        </>
      )}

      <SubscriptionGroupFormModal
        appId={appId}
        group={groupModalMode === "edit" ? selectedGroup : null}
        opened={groupModalMode !== null}
        onClose={() => setGroupModalMode(null)}
      />
      <GroupLocalizationsModal
        appId={appId}
        group={selectedGroup}
        opened={groupLocsOpen}
        onClose={() => setGroupLocsOpen(false)}
      />
      <SubscriptionFormModal
        appId={appId}
        group={selectedGroup}
        subscription={subModalMode === "edit" ? selectedSub : null}
        opened={subModalMode !== null}
        onClose={() => setSubModalMode(null)}
      />
      <IntroOffersModal
        appId={appId}
        subscription={selectedSub}
        opened={introOffersOpen}
        onClose={() => setIntroOffersOpen(false)}
      />
      <CloneVersionBumpModal
        appId={appId}
        target={
          selectedSub
            ? {
                kind: "subscription",
                subId: String(selectedSub.id),
                productId: selectedSub.product_id,
              }
            : null
        }
        opened={cloneOpen && !!selectedSub}
        onClose={() => setCloneOpen(false)}
      />
    </Stack>
  );
}

function IAPsTab({ appId }: { appId: string }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedIapId = searchParams.get("iap");
  const setSelectedIapId = useCallback(
    (value: string | null) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (value) next.set("iap", value);
          else next.delete("iap");
          return next;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  const [preview, setPreview] = useState<IAPPricePreviewResponse | null>(null);
  const [previewRequest, setPreviewRequest] = useState<PricePreviewRequest | null>(null);
  const [cloneIapOpen, setCloneIapOpen] = useState(false);

  const iapsQuery = useIAPs(appId);
  const { data: iaps, isLoading: iapsLoading } = iapsQuery;
  const { data: territories = [] } = useTerritories();
  const pricesQuery = useIAPPrices(appId, selectedIapId ?? "");
  const { data: priceData, isLoading: pricesLoading } = pricesQuery;
  const previewMutation = usePreviewIAPPrices();
  const { reset: cancelPreview } = previewMutation;
  // Without the reset, a preview still being calculated would arrive later, maybe on another product.
  const handleClearPreview = useCallback(() => {
    cancelPreview();
    setPreview(null);
    setPreviewRequest(null);
  }, [cancelPreview]);
  const applyMutation = useApplyIAPPrices();
  const syncMutation = useSyncIAPPrices();
  const syncPricePointsMutation = useSyncIAPPricePoints();
  const resolveMutation = useResolveIAPPrice();
  const { data: cacheStatus } = useIAPPricePointCacheStatus(
    appId,
    selectedIapId ?? "",
  );

  const iapOptions = useMemo(
    () =>
      (iaps ?? []).map((i: IAP) => ({
        value: String(i.id),
        label: `${i.name} (${i.product_id})`,
      })),
    [iaps],
  );

  const handleIapChange = useCallback(
    (value: string | null) => {
      setSelectedIapId(value);
      handleClearPreview();
    },
    [setSelectedIapId, handleClearPreview],
  );

  const handlePreview = useCallback(
    (_pAppId: string, _pSubId: string, data: PricePreviewRequest) => {
      if (!selectedIapId) return;
      previewMutation.mutate(
        { appId, iapId: selectedIapId, data },
        {
          onSuccess: (result) => {
            setPreview(result);
            setPreviewRequest(data);
          },
        },
      );
    },
    [appId, selectedIapId, previewMutation],
  );

  const manual = useManualPrices({
    productId: selectedIapId,
    prices: priceData?.prices ?? NO_ITEMS,
    previewItems: preview?.items ?? NO_ITEMS,
    clearPreview: handleClearPreview,
    resolve: (territory_code, price) =>
      resolveMutation.mutateAsync({ appId, iapId: selectedIapId ?? "", territory_code, price }),
  });
  const { mergedPreviewItems, discard, discardApplied } = manual;

  const handleApply = useCallback(
    (
      _pAppId: string,
      _pSubId: string,
      items: { territory_code: string; price_point_id: string; force?: boolean }[],
    ) => {
      if (!selectedIapId) return;
      const product = iapOptions.find((o) => o.value === selectedIapId)?.label ?? "";
      const apply = (data: PriceApplyRequest) =>
        applyMutation.mutate(
          { appId, iapId: selectedIapId, data },
          {
            onSuccess: (result) => {
              discardApplied(selectedIapId);
              offerForce(product, result, data, apply);
            },
          },
        );
      apply({ items, source_config: previewRequest });
    },
    [appId, selectedIapId, applyMutation, previewRequest, discardApplied, iapOptions],
  );

  const selectedIap = useMemo(() => {
    if (!selectedIapId) return null;
    return iaps?.find((i: IAP) => String(i.id) === selectedIapId) ?? null;
  }, [iaps, selectedIapId]);

  // Map IAP prices to PricePoint[] for PriceGrid (add default vat_rate)
  const gridPrices: PricePoint[] = useMemo(
    () =>
      (priceData?.prices ?? []).map((p) => ({
        territory_code: p.territory_code,
        territory_name: p.territory_name,
        currency_code: p.currency_code,
        customer_price: p.customer_price,
        proceeds: p.proceeds,
        price_point_id: p.price_point_id,
        vat_rate: 0,
      })),
    [priceData],
  );

  const exportPrices: PriceExportItem[] = useMemo(
    () =>
      (priceData?.prices ?? []).map((p) => ({
        territory_code: p.territory_code,
        territory_name: p.territory_name,
        currency_code: p.currency_code,
        customer_price: p.customer_price,
        proceeds: p.proceeds,
      })),
    [priceData],
  );

  const panelPreview = useMemo(
    () =>
      toPanelPreview(
        mergedPreviewItems,
        preview && {
          subscription_id: preview.iap_id,
          subscription_name: preview.iap_name,
          index_type: preview.index_type,
          base_price: preview.base_price,
        },
      ),
    [mergedPreviewItems, preview],
  );

  if (iapsLoading) {
    return (
      <Stack gap="md">
        <Skeleton height={40} width={300} />
        <Skeleton height={200} />
      </Stack>
    );
  }

  if (iapsQuery.isLoadingError) {
    return <QueryError query={iapsQuery} what="the in-app purchases" />;
  }

  if (!iaps || iaps.length === 0) {
    return (
      <>
        <QueryError query={iapsQuery} what="the in-app purchases" />
        <Paper withBorder p="xl" ta="center" radius="md">
          <Stack align="center" gap="sm">
            <IconCoin size={48} color="var(--mantine-color-dimmed)" />
            <Title order={4} c="dimmed">
              No in-app purchases found
            </Title>
            <Text c="dimmed" size="sm" maw={400}>
              Sync your app data from App Store Connect to see in-app purchases
              and their pricing.
            </Text>
          </Stack>
        </Paper>
      </>
    );
  }

  return (
    <Stack gap="md">
      <QueryError query={iapsQuery} what="the in-app purchases" />
      <Group align="flex-end">
        <Group grow align="flex-end" style={{ flex: 1, maxWidth: 400 }}>
          <Select
            label="In-App Purchase"
            placeholder="Select an IAP..."
            data={iapOptions}
            value={selectedIapId}
            onChange={handleIapChange}
            size="sm"
            searchable
          />
        </Group>
        {selectedIapId && (
          <Group gap="xs">
            <Tooltip label="Clone & version-bump (recreate as _v2)" withArrow>
              <ActionIcon
                variant="light"
                size="lg"
                color="orange"
                onClick={() => setCloneIapOpen(true)}
              >
                <IconCopy size={16} />
              </ActionIcon>
            </Tooltip>
            <Button
              variant="light"
              size="sm"
              leftSection={<IconRefresh size={16} />}
              loading={syncMutation.isPending}
              onClick={() =>
                syncMutation.mutate({ appId, iapId: selectedIapId })
              }
            >
              Sync Prices
            </Button>
            <Tooltip
              label={
                cacheStatus?.synced_at
                  ? `Synced ${new Date(cacheStatus.synced_at).toLocaleDateString()}`
                  : "Not synced yet"
              }
              withArrow
            >
              <Button
                variant="light"
                size="sm"
                color={cacheStatus?.cached_territories ? "grape" : "orange"}
                leftSection={<IconCoins size={16} />}
                rightSection={
                  cacheStatus?.cached_territories ? (
                    <Badge
                      size="sm"
                      variant="filled"
                      color="grape"
                      circle
                      styles={{ root: { padding: 0, width: 20, height: 20, minWidth: 20 } }}
                    >
                      <IconCheck size={12} />
                    </Badge>
                  ) : null
                }
                loading={syncPricePointsMutation.isPending}
                onClick={() =>
                  syncPricePointsMutation.mutate({ appId, iapId: selectedIapId })
                }
              >
                {cacheStatus?.cached_territories
                  ? `Price Tiers (${cacheStatus.cached_territories})`
                  : "Sync Price Tiers"}
              </Button>
            </Tooltip>
          </Group>
        )}
      </Group>

      {selectedIapId && (
        <>
          <PriceMultiplierPanel
            appId={appId}
            subId={selectedIapId}
            territories={territories}
            preview={panelPreview}
            forcedTerritories={manual.grid.forcedTerritories}
            onPreview={handlePreview}
            onApply={handleApply}
            onClearPreview={discard}
            isPreviewLoading={previewMutation.isPending}
            isApplyLoading={applyMutation.isPending}
          />

          <Group justify="flex-end">
            <ExportImportButtons
              subscriptionName={selectedIap?.name ?? "IAP Prices"}
              prices={exportPrices}
              onImport={manual.onImport}
              importDisabled={!priceData || applyMutation.isPending}
            />
          </Group>

          <QueryError query={pricesQuery} what="the prices" />
          <PriceGrid
            prices={gridPrices}
            previewItems={mergedPreviewItems}
            isLoading={pricesLoading}
            noRecordsText={pricesQuery.isLoadingError ? NOT_LOADED : undefined}
            {...manual.grid}
          />
        </>
      )}
      <CloneVersionBumpModal
        appId={appId}
        target={
          selectedIap
            ? {
                kind: "iap",
                iapId: String(selectedIap.id),
                productId: selectedIap.product_id,
              }
            : null
        }
        opened={cloneIapOpen && !!selectedIap}
        onClose={() => setCloneIapOpen(false)}
      />
    </Stack>
  );
}

function LocalizationsTab({ appId }: { appId: string }) {
  const [selectedGroupId, setSelectedGroupId] = useState<string | null>(null);
  const [selectedSubId, setSelectedSubId] = useState<string | null>(null);
  const [selectedIapId, setSelectedIapId] = useState<string | null>(null);
  const [mode, setMode] = useState<"subscription" | "iap">("subscription");

  const groupsQuery = useSubscriptions(appId);
  const { data: groups, isLoading: groupsLoading } = groupsQuery;
  const iapsQuery = useIAPs(appId);
  const { data: iaps } = iapsQuery;

  const subLocsQuery = useSubscriptionLocalizations(appId, selectedSubId ?? "");
  const { data: subLocalizations = [], isLoading: subLocsLoading } = subLocsQuery;
  const saveSubLocs = useSaveProductTexts("subscriptions");

  const iapLocsQuery = useIAPLocalizations(appId, selectedIapId ?? "");
  const { data: iapLocalizations = [], isLoading: iapLocsLoading } = iapLocsQuery;
  const saveIapLocs = useSaveProductTexts("iaps");

  const subScreenshotQuery = useSubscriptionScreenshot(appId, selectedSubId ?? "");
  const { data: subScreenshot, isLoading: subScreenshotLoading } = subScreenshotQuery;
  const uploadSubScreenshot = useUploadSubscriptionScreenshot();

  const iapScreenshotQuery = useIAPScreenshot(appId, selectedIapId ?? "");
  const { data: iapScreenshot, isLoading: iapScreenshotLoading } = iapScreenshotQuery;
  const uploadIapScreenshot = useUploadIAPScreenshot();

  const groupOptions = useMemo(
    () =>
      (groups ?? []).map((g: SubscriptionGroup) => ({
        value: String(g.id),
        label: g.name,
      })),
    [groups],
  );

  const selectedGroup = useMemo(
    () =>
      groups?.find(
        (g: SubscriptionGroup) => String(g.id) === selectedGroupId,
      ) ?? null,
    [groups, selectedGroupId],
  );

  const subOptions = useMemo(
    () =>
      (selectedGroup?.subscriptions ?? []).map((s: Subscription) => ({
        value: String(s.id),
        label: `${s.name} (${s.product_id})`,
      })),
    [selectedGroup],
  );

  const iapOptions = useMemo(
    () =>
      (iaps ?? []).map((i: IAP) => ({
        value: String(i.id),
        label: `${i.name} (${i.product_id})`,
      })),
    [iaps],
  );

  // A retry of the subscriptions must not unmount the in-app purchase editor.
  if (groupsLoading && mode === "subscription") {
    return <Skeleton height={200} />;
  }

  return (
    <Stack gap="md">
      <SegmentedControl
        data={[
          { value: "subscription", label: "Subscriptions" },
          { value: "iap", label: "In-App Purchases" },
        ]}
        value={mode}
        onChange={(v) => setMode(v as "subscription" | "iap")}
        size="sm"
      />

      <QueryError
        query={mode === "iap" ? iapsQuery : groupsQuery}
        what={mode === "iap" ? "the in-app purchases" : "the subscriptions"}
      />

      {mode === "subscription" && (
        <>
          <Group grow align="flex-end" style={{ maxWidth: 600 }}>
            <Select
              label="Subscription Group"
              placeholder="Select a group..."
              data={groupOptions}
              value={selectedGroupId}
              onChange={(v) => {
                setSelectedGroupId(v);
                setSelectedSubId(null);
              }}
              size="sm"
            />
            <Select
              label="Subscription"
              placeholder="Select a subscription..."
              data={subOptions}
              value={selectedSubId}
              onChange={setSelectedSubId}
              disabled={!selectedGroupId}
              size="sm"
            />
          </Group>

          {selectedSubId && (
            <>
              <QueryError query={subScreenshotQuery} what="the review screenshot" />
              <ReviewScreenshotUpload
                screenshot={subScreenshot}
                notLoaded={subScreenshotQuery.isLoadingError}
                onUpload={(file) =>
                  uploadSubScreenshot.mutate({
                    appId,
                    subId: selectedSubId,
                    file,
                  })
                }
                isUploading={uploadSubScreenshot.isPending}
                isLoading={subScreenshotLoading}
              />
              <QueryError query={subLocsQuery} what="the localizations" />
              {!subLocsQuery.isLoadingError && (
                <LocalizationEditor
                  key={selectedSubId}
                  localizations={subLocalizations}
                  onSave={(save, onSaved) =>
                    saveSubLocs.mutate(
                      { appId, productId: selectedSubId, save },
                      { onSuccess: onSaved },
                    )
                  }
                  isSaving={saveSubLocs.isPending}
                  isLoading={subLocsLoading}
                />
              )}
            </>
          )}
        </>
      )}

      {mode === "iap" && (
        <>
          <Group grow align="flex-end" style={{ maxWidth: 400 }}>
            <Select
              label="In-App Purchase"
              placeholder="Select an IAP..."
              data={iapOptions}
              value={selectedIapId}
              onChange={setSelectedIapId}
              size="sm"
            />
          </Group>

          {selectedIapId && (
            <>
              <QueryError query={iapScreenshotQuery} what="the review screenshot" />
              <ReviewScreenshotUpload
                screenshot={iapScreenshot}
                notLoaded={iapScreenshotQuery.isLoadingError}
                onUpload={(file) =>
                  uploadIapScreenshot.mutate({
                    appId,
                    iapId: selectedIapId,
                    file,
                  })
                }
                isUploading={uploadIapScreenshot.isPending}
                isLoading={iapScreenshotLoading}
              />
              <QueryError query={iapLocsQuery} what="the localizations" />
              {!iapLocsQuery.isLoadingError && (
                <LocalizationEditor
                  key={selectedIapId}
                  localizations={iapLocalizations}
                  onSave={(save, onSaved) =>
                    saveIapLocs.mutate(
                      { appId, productId: selectedIapId, save },
                      { onSuccess: onSaved },
                    )
                  }
                  isSaving={saveIapLocs.isPending}
                  isLoading={iapLocsLoading}
                />
              )}
            </>
          )}
        </>
      )}
    </Stack>
  );
}

export default function PricingPage() {
  const { id } = useParams<{ id: string }>();
  const appId = id ?? "";
  const { data: app, isLoading } = useApp(appId);

  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = searchParams.get("tab") ?? "subscriptions";
  const setActiveTab = (value: string | null) => {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value && value !== "subscriptions") next.set("tab", value);
        else next.delete("tab");
        return next;
      },
      { replace: true },
    );
  };

  return (
    <Container size="xl">
      {isLoading ? (
        <Stack gap="sm" mb="lg">
          <Skeleton height={32} width={300} />
          <Skeleton height={16} width={200} />
        </Stack>
      ) : (
        <div style={{ marginBottom: "var(--mantine-spacing-lg)" }}>
          <Title order={2}>{app?.name ?? "App"} - Price Management</Title>
          <Text c="dimmed" size="sm" mt={4}>
            Configure and manage pricing across territories.
          </Text>
        </div>
      )}

      <Tabs value={activeTab} onChange={setActiveTab}>
        <Tabs.List>
          <Tabs.Tab
            value="subscriptions"
            leftSection={<IconReceipt size={16} />}
          >
            Subscriptions
          </Tabs.Tab>
          <Tabs.Tab value="iap" leftSection={<IconCoin size={16} />}>
            In-App Purchases
          </Tabs.Tab>
          <Tabs.Tab
            value="localizations"
            leftSection={<IconLanguage size={16} />}
          >
            Localizations
          </Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="subscriptions" pt="md">
          <SubscriptionsTab appId={appId} />
        </Tabs.Panel>

        <Tabs.Panel value="iap" pt="md">
          <IAPsTab appId={appId} />
        </Tabs.Panel>

        <Tabs.Panel value="localizations" pt="md">
          <LocalizationsTab key={appId} appId={appId} />
        </Tabs.Panel>
      </Tabs>
    </Container>
  );
}
