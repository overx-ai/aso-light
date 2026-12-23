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
  useSaveSubscriptionLocalizations,
  useIAPLocalizations,
  useSaveIAPLocalizations,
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
import ReviewScreenshotUpload from "@/components/pricing/ReviewScreenshotUpload";
import type {
  IntroOfferDuration,
  PricePreviewRequest,
  PricePreviewResponse,
  PricePreviewItem,
  PriceExportItem,
  PriceImportItem,
  PricePoint,
  LocalizationCreate,
  Subscription,
  SubscriptionGroup,
  IAP,
  IAPPricePreviewResponse,
} from "@/types";

// Mirrors backend SAFETY_BAND_PCT (app/api/v1/pricing.py).
const SAFETY_BAND_PCT = 50;

const MANUAL_PREVIEW_BASE: Omit<PricePreviewResponse, "items"> = {
  subscription_id: 0,
  subscription_name: "",
  index_type: "manual",
  base_price: 0,
};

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
  const handleClearPreview = useCallback(() => {
    setPreview(null);
    setPreviewRequest(null);
  }, []);
  const [manualTerritories, setManualTerritories] = useState<Set<string>>(new Set());
  const [manualItems, setManualItems] = useState<Map<string, PricePreviewItem>>(new Map());
  const [forcedTerritories, setForcedTerritories] = useState<Set<string>>(new Set());

  // Write-path modal state
  const [groupModalMode, setGroupModalMode] = useState<"create" | "edit" | null>(null);
  const [groupLocsOpen, setGroupLocsOpen] = useState(false);
  const [subModalMode, setSubModalMode] = useState<"create" | "edit" | null>(null);
  const [introOffersOpen, setIntroOffersOpen] = useState(false);
  const [cloneOpen, setCloneOpen] = useState(false);

  const handleToggleForce = useCallback((territoryCode: string) => {
    setForcedTerritories((prev) => {
      const next = new Set(prev);
      if (next.has(territoryCode)) next.delete(territoryCode);
      else next.add(territoryCode);
      return next;
    });
  }, []);

  const { data: groups, isLoading: groupsLoading } = useSubscriptions(appId);
  const { data: territories = [] } = useTerritories();
  const {
    data: priceData,
    isLoading: pricesLoading,
  } = useSubscriptionPrices(appId, selectedSubId ?? "");
  const previewMutation = usePreviewPrices();
  const applyMutation = useApplyPrices();
  const syncMutation = useSyncSubscriptionPrices();
  const syncPricePointsMutation = useSyncPricePoints();
  const resolveMutation = useResolvePrice();
  const { data: cacheStatus } = usePricePointCacheStatus(
    appId,
    selectedSubId ?? "",
  );
  const { data: introOffers = [] } = useIntroOffers(
    appId,
    selectedSubId ?? "",
  );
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

  const handleApply = useCallback(
    (
      pAppId: string,
      pSubId: string,
      items: { territory_code: string; price_point_id: string; force?: boolean }[],
      introOffer?: { duration: IntroOfferDuration; number_of_periods: number } | null,
    ) => {
      applyMutation.mutate(
        {
          appId: pAppId,
          subId: pSubId,
          data: {
            items,
            ...(introOffer ? { intro_offer: introOffer } : {}),
            source_config: previewRequest,
          },
        },
        {
          onSuccess: () => {
            handleClearPreview();
            setForcedTerritories(new Set());
            setManualTerritories(new Set());
            setManualItems(new Map());
          },
        },
      );
    },
    [applyMutation, previewRequest, handleClearPreview],
  );

  const handleToggleManual = useCallback((territoryCode: string) => {
    setManualTerritories((prev) => {
      const next = new Set(prev);
      if (next.has(territoryCode)) {
        next.delete(territoryCode);
        setManualItems((m) => {
          const nm = new Map(m);
          nm.delete(territoryCode);
          return nm;
        });
      } else {
        next.add(territoryCode);
      }
      return next;
    });
  }, []);

  const handleManualPriceChange = useCallback(
    (territoryCode: string, price: number) => {
      if (!selectedSubId) return;
      resolveMutation.mutate(
        { appId, subId: selectedSubId, territory_code: territoryCode, price },
        {
          onSuccess: (resolved) => {
            // Find territory info from prices or preview
            const existing =
              priceData?.prices.find((p) => p.territory_code === territoryCode) ??
              preview?.items.find((i) => i.territory_code === territoryCode);
            const currentPrice = existing
              ? "customer_price" in existing
                ? existing.customer_price
                : existing.current_price
              : null;
            const diffPercent =
              currentPrice && currentPrice > 0
                ? Math.round(
                    ((resolved.customer_price - currentPrice) / currentPrice) * 100 * 100,
                  ) / 100
                : null;

            setManualItems((prev) => {
              const next = new Map(prev);
              next.set(territoryCode, {
                territory_code: territoryCode,
                territory_name:
                  existing && "territory_name" in existing
                    ? existing.territory_name
                    : territoryCode,
                currency_code: resolved.currency_code,
                current_price: currentPrice ?? null,
                suggested_price: resolved.customer_price,
                nearest_apple_price: resolved.customer_price,
                price_point_id: resolved.price_point_id,
                diff_percent: diffPercent,
                would_be_skipped:
                  diffPercent !== null && Math.abs(diffPercent) > SAFETY_BAND_PCT,
              });
              return next;
            });
          },
        },
      );
    },
    [appId, selectedSubId, resolveMutation, priceData, preview],
  );

  // Merge auto-preview with manual overrides
  const mergedPreviewItems = useMemo(() => {
    if (!preview && manualItems.size === 0) return null;
    const items = preview?.items ?? [];
    const merged = items.map((item) =>
      manualItems.has(item.territory_code)
        ? manualItems.get(item.territory_code)!
        : item,
    );
    // Add manual items for territories not in the preview
    for (const [tc, item] of manualItems) {
      if (!items.find((i) => i.territory_code === tc)) {
        merged.push(item);
      }
    }
    return merged.length > 0 ? merged : null;
  }, [preview, manualItems]);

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

  const handleImport = useCallback((_items: PriceImportItem[]) => {
    // Import results are displayed via notification from the hook.
    // Imported prices can be used for further processing in the future.
  }, []);

  if (groupsLoading) {
    return (
      <Stack gap="md">
        <Skeleton height={40} width={300} />
        <Skeleton height={200} />
      </Stack>
    );
  }

  if (!groups || groups.length === 0) {
    return (
      <>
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
            forcedTerritories={forcedTerritories}
            onPreview={handlePreview}
            onApply={handleApply}
            onClearPreview={handleClearPreview}
            isPreviewLoading={previewMutation.isPending}
            isApplyLoading={applyMutation.isPending}
            showIntroOffer
          />

          <Group justify="flex-end">
            <ExportImportButtons
              subscriptionName={selectedSub?.name ?? "Prices"}
              prices={exportPrices}
              onImport={handleImport}
            />
          </Group>

          <PriceGrid
            prices={priceData?.prices ?? []}
            previewItems={mergedPreviewItems}
            isLoading={pricesLoading}
            manualTerritories={manualTerritories}
            onToggleManual={handleToggleManual}
            onManualPriceChange={handleManualPriceChange}
            forcedTerritories={forcedTerritories}
            onToggleForce={handleToggleForce}
            introOffers={introOffers}
            availableTerritories={subAvailability?.territories}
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
                name: selectedSub.name,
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
  const handleClearPreview = useCallback(() => {
    setPreview(null);
    setPreviewRequest(null);
  }, []);
  const [manualTerritories, setManualTerritories] = useState<Set<string>>(new Set());
  const [manualItems, setManualItems] = useState<Map<string, PricePreviewItem>>(new Map());
  const [forcedTerritories, setForcedTerritories] = useState<Set<string>>(new Set());
  const [cloneIapOpen, setCloneIapOpen] = useState(false);

  const handleToggleForce = useCallback((territoryCode: string) => {
    setForcedTerritories((prev) => {
      const next = new Set(prev);
      if (next.has(territoryCode)) next.delete(territoryCode);
      else next.add(territoryCode);
      return next;
    });
  }, []);

  const { data: iaps, isLoading: iapsLoading } = useIAPs(appId);
  const { data: territories = [] } = useTerritories();
  const {
    data: priceData,
    isLoading: pricesLoading,
  } = useIAPPrices(appId, selectedIapId ?? "");
  const previewMutation = usePreviewIAPPrices();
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
      setManualTerritories(new Set());
      setManualItems(new Map());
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

  const handleApply = useCallback(
    (
      _pAppId: string,
      _pSubId: string,
      items: { territory_code: string; price_point_id: string; force?: boolean }[],
    ) => {
      if (!selectedIapId) return;
      applyMutation.mutate(
        { appId, iapId: selectedIapId, data: { items, source_config: previewRequest } },
        {
          onSuccess: () => {
            handleClearPreview();
            setForcedTerritories(new Set());
            setManualTerritories(new Set());
            setManualItems(new Map());
          },
        },
      );
    },
    [appId, selectedIapId, applyMutation, previewRequest, handleClearPreview],
  );

  const handleToggleManual = useCallback((territoryCode: string) => {
    setManualTerritories((prev) => {
      const next = new Set(prev);
      if (next.has(territoryCode)) {
        next.delete(territoryCode);
        setManualItems((m) => {
          const nm = new Map(m);
          nm.delete(territoryCode);
          return nm;
        });
      } else {
        next.add(territoryCode);
      }
      return next;
    });
  }, []);

  const handleManualPriceChange = useCallback(
    (territoryCode: string, price: number) => {
      if (!selectedIapId) return;
      resolveMutation.mutate(
        { appId, iapId: selectedIapId, territory_code: territoryCode, price },
        {
          onSuccess: (resolved) => {
            const existing =
              priceData?.prices.find((p) => p.territory_code === territoryCode) ??
              preview?.items.find((i) => i.territory_code === territoryCode);
            const currentPrice = existing
              ? "customer_price" in existing
                ? existing.customer_price
                : existing.current_price
              : null;
            const diffPercent =
              currentPrice && currentPrice > 0
                ? Math.round(
                    ((resolved.customer_price - currentPrice) / currentPrice) * 100 * 100,
                  ) / 100
                : null;

            setManualItems((prev) => {
              const next = new Map(prev);
              next.set(territoryCode, {
                territory_code: territoryCode,
                territory_name:
                  existing && "territory_name" in existing
                    ? existing.territory_name
                    : territoryCode,
                currency_code: resolved.currency_code,
                current_price: currentPrice ?? null,
                suggested_price: resolved.customer_price,
                nearest_apple_price: resolved.customer_price,
                price_point_id: resolved.price_point_id,
                diff_percent: diffPercent,
                would_be_skipped:
                  diffPercent !== null && Math.abs(diffPercent) > SAFETY_BAND_PCT,
              });
              return next;
            });
          },
        },
      );
    },
    [appId, selectedIapId, resolveMutation, priceData, preview],
  );

  // Merge auto-preview with manual overrides
  const mergedPreviewItems = useMemo(() => {
    if (!preview && manualItems.size === 0) return null;
    const items = preview?.items ?? [];
    const merged = items.map((item) =>
      manualItems.has(item.territory_code)
        ? manualItems.get(item.territory_code)!
        : item,
    );
    for (const [tc, item] of manualItems) {
      if (!items.find((i) => i.territory_code === tc)) {
        merged.push(item);
      }
    }
    return merged.length > 0 ? merged : null;
  }, [preview, manualItems]);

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

  const handleImport = useCallback((_items: PriceImportItem[]) => {
    // Import results are displayed via notification from the hook.
  }, []);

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

  if (!iaps || iaps.length === 0) {
    return (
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
    );
  }

  return (
    <Stack gap="md">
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
            forcedTerritories={forcedTerritories}
            onPreview={handlePreview}
            onApply={handleApply}
            onClearPreview={handleClearPreview}
            isPreviewLoading={previewMutation.isPending}
            isApplyLoading={applyMutation.isPending}
          />

          <Group justify="flex-end">
            <ExportImportButtons
              subscriptionName={selectedIap?.name ?? "IAP Prices"}
              prices={exportPrices}
              onImport={handleImport}
            />
          </Group>

          <PriceGrid
            prices={gridPrices}
            previewItems={mergedPreviewItems}
            isLoading={pricesLoading}
            manualTerritories={manualTerritories}
            onToggleManual={handleToggleManual}
            onManualPriceChange={handleManualPriceChange}
            forcedTerritories={forcedTerritories}
            onToggleForce={handleToggleForce}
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
                name: selectedIap.name,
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

  const { data: groups, isLoading: groupsLoading } = useSubscriptions(appId);
  const { data: iaps } = useIAPs(appId);

  const { data: subLocalizations = [], isLoading: subLocsLoading } =
    useSubscriptionLocalizations(appId, selectedSubId ?? "");
  const saveSubLocs = useSaveSubscriptionLocalizations();

  const { data: iapLocalizations = [], isLoading: iapLocsLoading } =
    useIAPLocalizations(appId, selectedIapId ?? "");
  const saveIapLocs = useSaveIAPLocalizations();

  const { data: subScreenshot, isLoading: subScreenshotLoading } =
    useSubscriptionScreenshot(appId, selectedSubId ?? "");
  const uploadSubScreenshot = useUploadSubscriptionScreenshot();

  const { data: iapScreenshot, isLoading: iapScreenshotLoading } =
    useIAPScreenshot(appId, selectedIapId ?? "");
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

  const handleSaveSubLocs = useCallback(
    (items: LocalizationCreate[], onSaved: () => void) => {
      if (!selectedSubId) return;
      saveSubLocs.mutate(
        { appId, subId: selectedSubId, localizations: items },
        { onSuccess: (result) => result.failed === 0 && onSaved() },
      );
    },
    [appId, selectedSubId, saveSubLocs],
  );

  const handleSaveIapLocs = useCallback(
    (items: LocalizationCreate[], onSaved: () => void) => {
      if (!selectedIapId) return;
      saveIapLocs.mutate(
        { appId, iapId: selectedIapId, localizations: items },
        { onSuccess: (result) => result.failed === 0 && onSaved() },
      );
    },
    [appId, selectedIapId, saveIapLocs],
  );

  if (groupsLoading) {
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
              <ReviewScreenshotUpload
                screenshot={subScreenshot}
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
              <LocalizationEditor
                key={selectedSubId}
                localizations={subLocalizations}
                onSave={handleSaveSubLocs}
                isSaving={saveSubLocs.isPending}
                isLoading={subLocsLoading}
              />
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
              <ReviewScreenshotUpload
                screenshot={iapScreenshot}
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
              <LocalizationEditor
                key={selectedIapId}
                localizations={iapLocalizations}
                onSave={handleSaveIapLocs}
                isSaving={saveIapLocs.isPending}
                isLoading={iapLocsLoading}
              />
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
