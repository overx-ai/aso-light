import { useState } from "react";
import { useParams } from "react-router-dom";
import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Container,
  Group,
  Image,
  Loader,
  Paper,
  Select,
  Stack,
  Text,
  TextInput,
  Title,
  Tooltip,
} from "@mantine/core";
import { DataTable } from "mantine-datatable";
import {
  IconAlertCircle,
  IconChartBar,
  IconDownload,
  IconPlayerPlay,
  IconPlus,
  IconTrash,
} from "@tabler/icons-react";
import QueryError, { NOT_LOADED } from "@/components/QueryError";
import { confirmAction } from "@/lib/confirm";
import {
  useAddVisibilityWatch,
  useApp,
  useDeleteVisibilityWatch,
  useExportCompetitorSites,
  usePollVisibilityWatch,
  useVisibilityAnomalies,
  useVisibilitySov,
  useVisibilityWatches,
} from "@/lib/hooks";
import type {
  AnomalyKind,
  CompetitorSiteOut,
  VisibilityWatchOut,
} from "@/types";
import VisibilityDrawer from "@/components/visibility/VisibilityDrawer";

const ANOMALY_BADGE: Record<
  AnomalyKind,
  { color: string; variant: "filled" | "light"; label: (delta: number) => string }
> = {
  surge: { color: "green", variant: "filled", label: (d) => `↑ ${Math.abs(d)}` },
  drop: { color: "red", variant: "filled", label: (d) => `↓ ${Math.abs(d)}` },
  new: { color: "blue", variant: "light", label: () => "new" },
  gone: { color: "gray", variant: "light", label: () => "gone" },
};

function AnomalyBadge({ kind, delta }: { kind: AnomalyKind; delta: number }) {
  const cfg = ANOMALY_BADGE[kind];
  return (
    <Badge size="xs" color={cfg.color} variant={cfg.variant} w={70}>
      {cfg.label(delta)}
    </Badge>
  );
}

const COUNTRY_OPTIONS = [
  { value: "us", label: "US" },
  { value: "gb", label: "GB" },
  { value: "de", label: "DE" },
  { value: "fr", label: "FR" },
  { value: "es", label: "ES" },
  { value: "it", label: "IT" },
  { value: "jp", label: "JP" },
  { value: "kr", label: "KR" },
  { value: "cn", label: "CN" },
  { value: "ru", label: "RU" },
  { value: "br", label: "BR" },
  { value: "mx", label: "MX" },
  { value: "in", label: "IN" },
  { value: "au", label: "AU" },
  { value: "ca", label: "CA" },
];

const CSV_HEADERS = [
  "name",
  "seller",
  "website",
  "app_store_url",
  "keywords",
] as const;

/** RFC-4180-style escaping plus spreadsheet formula-injection neutralization.
 * App/seller names come from the external iTunes API, so a field starting with
 * = + - @ (or tab/CR) is prefixed with a single quote to stop Excel/Sheets from
 * evaluating it as a formula on open; then quoted if it contains a comma, quote,
 * or newline. */
function csvEscape(value: string): string {
  const safe = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value;
  return /[",\n]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
}

function buildCsv(items: CompetitorSiteOut[]): string {
  const rows = items.map((it) =>
    [
      it.name,
      it.seller ?? "",
      it.website ?? "",
      it.app_store_url ?? "",
      it.keywords.join("; "),
    ]
      .map(csvEscape)
      .join(","),
  );
  return [CSV_HEADERS.join(","), ...rows].join("\n");
}

/** Lower-case, collapse non-alphanumerics to hyphens for a safe filename. */
function sanitizeFilename(name: string): string {
  return (
    name
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || "app"
  );
}

function downloadCsv(filename: string, csv: string): void {
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

export default function VisibilityPage() {
  const { id } = useParams<{ id: string }>();
  const appId = id ? Number(id) : 0;
  const { data: app } = useApp(id ?? "");

  const watchesQuery = useVisibilityWatches(appId);
  const sovQuery = useVisibilitySov(appId, 30);
  const anomaliesQuery = useVisibilityAnomalies(appId, 14, 5);
  const addMutation = useAddVisibilityWatch(appId);
  const deleteMutation = useDeleteVisibilityWatch(appId);
  const pollMutation = usePollVisibilityWatch(appId);
  const exportMutation = useExportCompetitorSites(appId);

  const [newText, setNewText] = useState("");
  const [newCountry, setNewCountry] = useState("us");
  const [selected, setSelected] = useState<VisibilityWatchOut | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const watches = watchesQuery.data?.items ?? [];

  if (!Number.isFinite(appId) || appId <= 0) {
    return (
      <Container size="xl">
        <Alert color="red" icon={<IconAlertCircle size={16} />}>
          Invalid app id.
        </Alert>
      </Container>
    );
  }

  const handleAdd = () => {
    if (!newText.trim()) return;
    addMutation.mutate(
      { text: newText.trim(), country: newCountry },
      {
        onSuccess: () => {
          setNewText("");
        },
      },
    );
  };

  const handleRowClick = (watch: VisibilityWatchOut) => {
    setSelected(watch);
    setDrawerOpen(true);
  };

  const handleExportSites = () => {
    exportMutation.mutate(undefined, {
      onSuccess: (items) => {
        const base = sanitizeFilename(app?.name ?? "app");
        downloadCsv(`${base}-competitor-sites.csv`, buildCsv(items));
      },
    });
  };

  return (
    <Container size="xl">
      <div style={{ marginBottom: "var(--mantine-spacing-md)" }}>
        <Group justify="space-between" align="center" wrap="nowrap">
          <Group gap="sm" align="center">
            <IconChartBar size={22} />
            <Title order={2}>{app?.name ?? "App"} — Keyword Visibility</Title>
          </Group>
          <Button
            leftSection={<IconDownload size={14} />}
            variant="light"
            size="xs"
            onClick={handleExportSites}
            loading={exportMutation.isPending}
            disabled={watches.length === 0}
          >
            Export sites (CSV)
          </Button>
        </Group>
        <Text c="dimmed" size="sm" mt={4}>
          Track who shows up in iTunes search for the keywords you care about.
          Snapshots are organic top-20 results; SOV counts how often each app
          lands in the top 3 over the last 30 days.
        </Text>
      </div>

      <Stack gap="sm">
        <Paper withBorder p="xs">
          <Group gap="xs" align="flex-end">
            <TextInput
              label="New keyword"
              placeholder="e.g., meditation"
              value={newText}
              onChange={(e) => setNewText(e.currentTarget.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") handleAdd();
              }}
              style={{ flex: 1 }}
              size="xs"
            />
            <Select
              label="Country"
              data={COUNTRY_OPTIONS}
              value={newCountry}
              onChange={(v) => setNewCountry(v ?? "us")}
              size="xs"
              style={{ width: 100 }}
              allowDeselect={false}
            />
            <Button
              leftSection={<IconPlus size={14} />}
              size="xs"
              onClick={handleAdd}
              loading={addMutation.isPending}
              disabled={!newText.trim()}
            >
              Watch
            </Button>
          </Group>
        </Paper>

        <QueryError query={watchesQuery} what="your watches" />
        <DataTable<VisibilityWatchOut>
          withTableBorder
          highlightOnHover
          striped
          records={watches}
          idAccessor="id"
          fetching={watchesQuery.isLoading}
          minHeight={watches.length === 0 ? 160 : undefined}
          noRecordsText={
            watchesQuery.isLoadingError
              ? NOT_LOADED
              : "No watches yet — add one above."
          }
          onRowClick={({ record }) => handleRowClick(record)}
          columns={[
            {
              accessor: "text",
              title: "Keyword",
              render: (r) => (
                <Text size="sm" fw={500}>
                  {r.text}
                </Text>
              ),
            },
            {
              accessor: "country",
              title: "Country",
              width: 90,
              render: (r) => (
                <Badge size="xs" variant="light" color="gray">
                  {r.country.toUpperCase()}
                </Badge>
              ),
            },
            {
              accessor: "last_polled_at",
              title: "Last poll",
              width: 180,
              render: (r) => (
                <Text size="xs" c="dimmed">
                  {r.last_polled_at
                    ? new Date(r.last_polled_at).toLocaleString()
                    : "never"}
                </Text>
              ),
            },
            {
              accessor: "results_count",
              title: "Results",
              width: 90,
              render: (r) => (
                <Text size="xs" c="dimmed">
                  {r.latest_snapshot?.results_count ?? 0}
                </Text>
              ),
            },
            {
              accessor: "actions",
              title: "",
              width: 130,
              textAlign: "right" as const,
              render: (r) => (
                <Group gap="xs" justify="flex-end" wrap="nowrap">
                  <Tooltip label="Poll iTunes now" withArrow>
                    <ActionIcon
                      size="sm"
                      variant="light"
                      onClick={(e) => {
                        e.stopPropagation();
                        pollMutation.mutate(r.id);
                      }}
                      loading={
                        pollMutation.isPending &&
                        pollMutation.variables === r.id
                      }
                    >
                      <IconPlayerPlay size={14} />
                    </ActionIcon>
                  </Tooltip>
                  <Tooltip label="Stop watching" withArrow>
                    <ActionIcon
                      size="sm"
                      variant="subtle"
                      color="red"
                      onClick={(e) => {
                        e.stopPropagation();
                        confirmAction({
                          title: "Stop watching",
                          message: `Stop watching "${r.text}" (${r.country.toUpperCase()})? All its saved snapshots are deleted.`,
                          destructive: true,
                          onConfirm: () => deleteMutation.mutate(r.id),
                        });
                      }}
                      loading={
                        deleteMutation.isPending &&
                        deleteMutation.variables === r.id
                      }
                      aria-label="Stop watching"
                    >
                      <IconTrash size={14} />
                    </ActionIcon>
                  </Tooltip>
                </Group>
              ),
            },
          ]}
        />

        <Paper withBorder p="md">
          <Group justify="space-between" mb="sm">
            <Text size="sm" fw={600}>
              Anomalies — last 14 days, ≥5-position swing
            </Text>
            {anomaliesQuery.isLoading && <Loader size="xs" />}
          </Group>
          <QueryError query={anomaliesQuery} what="the anomalies" />
          {anomaliesQuery.isLoadingError ? null : (anomaliesQuery.data?.items ?? []).every(
            (w) => w.anomalies.length === 0,
          ) ? (
            <Text size="xs" c="dimmed">
              No anomalies detected. Need 2+ snapshots per watch for
              comparison.
            </Text>
          ) : (
            <Stack gap="md">
              {(anomaliesQuery.data?.items ?? [])
                .filter((w) => w.anomalies.length > 0)
                .map((w) => (
                  <Stack key={w.watch_id} gap={4}>
                    <Group gap="xs">
                      <Text size="xs" fw={600}>
                        {w.text}
                      </Text>
                      <Badge size="xs" variant="light" color="gray">
                        {w.country.toUpperCase()}
                      </Badge>
                      <Text size="xs" c="dimmed">
                        {w.polls} poll{w.polls === 1 ? "" : "s"}
                      </Text>
                    </Group>
                    <Stack gap={2}>
                      {w.anomalies.map((a) => (
                        <Group
                          key={`${a.kind}-${a.track_id}`}
                          gap="xs"
                          wrap="nowrap"
                        >
                          <AnomalyBadge kind={a.kind} delta={a.delta} />
                          <Image
                            src={a.icon_url}
                            w={20}
                            h={20}
                            radius="sm"
                            fallbackSrc="https://placehold.co/20?text=?"
                          />
                          <Text
                            size="xs"
                            fw={500}
                            truncate
                            style={{ width: 200 }}
                          >
                            {a.name}
                          </Text>
                          <Text size="xs" c="dimmed">
                            {a.prev_median_position != null
                              ? `was #${a.prev_median_position}`
                              : "—"}{" "}
                            →{" "}
                            {a.latest_position != null
                              ? `#${a.latest_position}`
                              : "gone"}
                          </Text>
                        </Group>
                      ))}
                    </Stack>
                  </Stack>
                ))}
            </Stack>
          )}
        </Paper>

        <Paper withBorder p="md">
          <Group justify="space-between" mb="sm">
            <Text size="sm" fw={600}>
              Share of voice — top 3 (last 30 days)
            </Text>
            {sovQuery.isLoading && <Loader size="xs" />}
          </Group>
          <QueryError query={sovQuery} what="the share of voice" />
          {sovQuery.data?.items?.length === 0 ? (
            <Text size="xs" c="dimmed">
              No data yet. Poll a watch a few times to start collecting.
            </Text>
          ) : (
            <Stack gap="md">
              {(sovQuery.data?.items ?? []).map((sov) => (
                <Stack key={sov.watch_id} gap={4}>
                  <Group gap="xs">
                    <Text size="xs" fw={600}>
                      {sov.text}
                    </Text>
                    <Badge size="xs" variant="light" color="gray">
                      {sov.country.toUpperCase()}
                    </Badge>
                    <Text size="xs" c="dimmed">
                      {sov.polls} poll{sov.polls === 1 ? "" : "s"}
                    </Text>
                  </Group>
                  {sov.entries.length === 0 ? (
                    <Text size="xs" c="dimmed">
                      No top-3 hits recorded yet.
                    </Text>
                  ) : (
                    <Stack gap={2}>
                      {sov.entries.map((e) => (
                        <Group key={e.track_id} gap="xs" wrap="nowrap">
                          <Image
                            src={e.icon_url}
                            w={20}
                            h={20}
                            radius="sm"
                            fallbackSrc="https://placehold.co/20?text=?"
                          />
                          <Text size="xs" fw={500} truncate style={{ width: 200 }}>
                            {e.name}
                          </Text>
                          <div
                            style={{
                              flex: 1,
                              height: 8,
                              borderRadius: 4,
                              background: "var(--mantine-color-gray-2)",
                              position: "relative",
                            }}
                          >
                            <div
                              style={{
                                width: `${e.sov_pct}%`,
                                height: "100%",
                                borderRadius: 4,
                                background:
                                  "var(--mantine-color-blue-5)",
                              }}
                            />
                          </div>
                          <Text size="xs" c="dimmed" w={60} ta="right">
                            {e.sov_pct}%
                          </Text>
                        </Group>
                      ))}
                    </Stack>
                  )}
                </Stack>
              ))}
            </Stack>
          )}
        </Paper>
      </Stack>

      <VisibilityDrawer
        appId={appId}
        watch={selected}
        opened={drawerOpen}
        onClose={() => setDrawerOpen(false)}
      />
    </Container>
  );
}
