import { useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Code,
  Container,
  CopyButton,
  Group,
  Loader,
  Paper,
  SegmentedControl,
  Select,
  Stack,
  Text,
  Title,
  Tooltip,
} from "@mantine/core";
import { useLocalStorage } from "@mantine/hooks";
import { DataTable } from "mantine-datatable";
import {
  IconAlertCircle,
  IconAlertTriangle,
  IconCash,
  IconChecks,
  IconInfoCircle,
  IconEyeOff,
} from "@tabler/icons-react";
import QueryError from "@/components/QueryError";
import {
  useApp,
  useASACredentials,
  useAsoCheck,
  usePaidOrganicJoin,
} from "@/lib/hooks";
import {
  canDismiss,
  issueKey,
  parseDismissed,
  visibleIssues,
} from "@/lib/dismissedIssues";
import type {
  AsoCheckOut,
  AsoCountryScore,
  AsoFixOut,
  AsoIssueOut,
  AsoIssueSeverity,
  AsoScorePart,
} from "@/types";

const PART_LABEL: Record<AsoScorePart, string> = {
  rankings: "Rankings",
  listing: "Listing",
  competition: "Competition",
};

const PART_HINT: Record<AsoScorePart, string> = {
  rankings: "Your ranks, weighted by popularity. Counts 40%.",
  listing: "Keywords your texts cover, and how much space you use. Counts 40%.",
  competition: "How easy your keywords are to rank for. Counts 20%.",
};

const SEV_COLOR: Record<AsoIssueSeverity, string> = {
  error: "red",
  warning: "yellow",
  info: "blue",
};

const SEV_LABEL: Record<AsoIssueSeverity, string> = {
  error: "Error",
  warning: "Warning",
  info: "Info",
};

function SevBadge({ severity }: { severity: AsoIssueSeverity }) {
  return (
    <Badge size="xs" color={SEV_COLOR[severity]} variant="light">
      {SEV_LABEL[severity]}
    </Badge>
  );
}

function PaidCoverageSection({ appId }: { appId: number }) {
  const creds = useASACredentials();
  const join = usePaidOrganicJoin(appId, 30);

  // Hide entirely if ASA isn't connected AND there's no paid signal at all.
  const credsLoaded = !creds.isLoading;
  const hasCreds = (creds.data ?? []).length > 0;
  const rows = join.data ?? [];
  const anyPaid = rows.some((r) => r.paid_impressions_30d > 0);

  if (credsLoaded && !hasCreds && !anyPaid) return null;
  if (join.isLoading) return null;
  if (join.isLoadingError) {
    return <QueryError query={join} what="the paid coverage" />;
  }

  const tracked = rows;
  const withPaid = tracked.filter((r) => r.paid_impressions_30d > 0);
  const withoutPaid = tracked.filter((r) => r.paid_impressions_30d === 0);

  return (
    <Paper withBorder p="md" radius="md">
      <Group gap="xs" mb="xs">
        <IconCash size={18} color="var(--mantine-color-blue-6)" />
        <Text fw={600} size="sm">
          ASA Paid Coverage
        </Text>
      </Group>
      <Group gap="md" wrap="wrap" mb="sm">
        <Badge variant="light" color="green" size="sm">
          {withPaid.length} tracked terms with paid bids
        </Badge>
        <Badge variant="light" color="yellow" size="sm">
          {withoutPaid.length} tracked terms without paid coverage
        </Badge>
      </Group>

      {withoutPaid.length === 0 ? (
        <Text size="sm" c="dimmed">
          Every tracked keyword is also covered by an ASA bid. Nice.
        </Text>
      ) : (
        <Stack gap="xs">
          <Text size="xs" c="dimmed">
            Consider bidding on these tracked terms in Apple Search Ads:
          </Text>
          <Group gap="xs" wrap="wrap">
            {withoutPaid.slice(0, 30).map((r) => (
              <Badge
                key={`${r.term}-${r.territory_code}`}
                variant="outline"
                color="yellow"
                size="sm"
              >
                {r.term}
                <Text component="span" ml={4} size="xs" c="dimmed">
                  {r.organic_rank !== null && `#${r.organic_rank} `}
                  {r.territory_code}
                </Text>
              </Badge>
            ))}
            {withoutPaid.length > 30 && (
              <Text size="xs" c="dimmed">
                +{withoutPaid.length - 30} more
              </Text>
            )}
          </Group>
        </Stack>
      )}
    </Paper>
  );
}

function FixCard({ fix }: { fix: AsoFixOut }) {
  return (
    <Paper withBorder radius="sm" p="xs">
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <Stack gap={4}>
          <Group gap="xs">
            <Badge size="xs" variant="light" color="gray">
              {fix.locale}
            </Badge>
            <Text size="sm" fw={500}>
              {fix.message}
            </Text>
          </Group>
          <Text size="xs" c="dimmed">
            {fix.suggestion}
          </Text>
          {fix.value && <Code block>{fix.value}</Code>}
          {fix.value && (
            <Text size="xs" c="dimmed">
              Covers: {fix.terms.join(", ")}
            </Text>
          )}
        </Stack>
        <Stack gap={4} align="flex-end">
          <Tooltip label="Popularity of the keywords it covers, less for hard ones">
            <Badge variant="light" color="green">
              +{fix.gain}
            </Badge>
          </Tooltip>
          {fix.value && (
            <CopyButton value={fix.value}>
              {({ copied, copy }) => (
                <Button size="compact-xs" variant="light" onClick={copy}>
                  {copied ? "Copied" : "Copy"}
                </Button>
              )}
            </CopyButton>
          )}
        </Stack>
      </Group>
    </Paper>
  );
}

function ScoreSection({ audit }: { audit: AsoCheckOut }) {
  const [chosen, setChosen] = useState<string | null>(null);
  const country: AsoCountryScore | undefined =
    audit.countries.find((c) => c.territory_code === chosen) ??
    audit.countries[0];
  if (!country) return null;

  return (
    <Paper withBorder p="md" radius="md">
      <Stack gap="sm">
        <Group justify="space-between" align="flex-end">
          <Group gap="xl" align="flex-end">
            <Stack gap={0}>
              <Text size="xs" c="dimmed">
                All countries
              </Text>
              <Text fw={700} size="xl">
                {audit.score} / 100
              </Text>
            </Stack>
            <Select
              size="xs"
              label="Country"
              searchable
              allowDeselect={false}
              w={260}
              data={audit.countries.map((c) => ({
                value: c.territory_code,
                label: `${c.name}: ${c.score}${c.missing.length > 0 ? " (partial)" : ""}`,
              }))}
              value={country.territory_code}
              onChange={setChosen}
            />
          </Group>
          <Text size="xs" c="dimmed" maw={420}>
            Our own estimate from stored data, not Apple's. In the average,
            large markets count more. Refresh the ranks on the Keywords page for
            current values.
          </Text>
        </Group>

        <Group gap="xs" align="stretch">
          <Paper withBorder radius="sm" p="xs" miw={120}>
            <Text size="xs" c="dimmed">
              {country.name}
            </Text>
            <Text fw={700}>{country.score}</Text>
            {country.missing.length > 0 && (
              <Badge size="xs" variant="light" color="yellow">
                Partial
              </Badge>
            )}
          </Paper>
          {(Object.keys(PART_LABEL) as AsoScorePart[]).map((part) => (
            <Tooltip key={part} label={PART_HINT[part]}>
              <Paper withBorder radius="sm" p="xs" miw={120}>
                <Text size="xs" c="dimmed">
                  {PART_LABEL[part]}
                </Text>
                <Text fw={600} c={country[part] === null ? "dimmed" : undefined}>
                  {country[part] ?? "Not known yet"}
                </Text>
              </Paper>
            </Tooltip>
          ))}
        </Group>

        <Text size="xs" c="dimmed">
          {country.terms} tracked keyword(s), {country.uncovered} in no field
          {country.unchecked > 0 && `, ${country.unchecked} not checked yet`}.
        </Text>

        {country.fixes.length > 0 && !audit.keywords_editable && (
          <Alert color="blue" p="xs">
            The keyword field is locked now. You can use these with the next app
            version.
          </Alert>
        )}
        {country.fixes.map((fix) => (
          <FixCard key={`${fix.code}-${fix.terms.join()}`} fix={fix} />
        ))}
      </Stack>
    </Paper>
  );
}

export default function AsoCheckPage() {
  const { id } = useParams<{ id: string }>();
  const appId = id ? Number(id) : 0;
  const { data: app } = useApp(id ?? "");
  const auditQuery = useAsoCheck(appId);

  const [severity, setSeverity] = useState<"all" | AsoIssueSeverity>("all");
  const [locale, setLocale] = useState<string>("any");
  const [dismissed, setDismissed] = useLocalStorage<string[]>({
    key: `aso_dismissed_${appId}`,
    defaultValue: [],
    deserialize: parseDismissed,
  });
  const issues = useMemo(
    () => visibleIssues(auditQuery.data?.items ?? [], dismissed),
    [auditQuery.data, dismissed],
  );
  const hiddenCount = (auditQuery.data?.items.length ?? 0) - issues.length;

  const localeOptions = useMemo(() => {
    const base = [{ value: "any", label: "Any locale" }];
    if (!auditQuery.data) return base;
    const locales = new Set<string>();
    for (const issue of auditQuery.data.items) {
      if (issue.locale) locales.add(issue.locale);
    }
    return [
      ...base,
      ...Array.from(locales)
        .sort()
        .map((l) => ({ value: l, label: l })),
    ];
  }, [auditQuery.data]);

  const filtered: AsoIssueOut[] = useMemo(() => {
    return issues.filter(
      (i) =>
        (severity === "all" || i.severity === severity) &&
        (locale === "any" || i.locale === locale),
    );
  }, [issues, severity, locale]);

  if (!Number.isFinite(appId) || appId <= 0) {
    return (
      <Container size="xl">
        <Alert color="red" icon={<IconAlertCircle size={16} />}>
          Invalid app id.
        </Alert>
      </Container>
    );
  }

  const summary = auditQuery.data?.summary;

  return (
    <Container size="xl">
      <div style={{ marginBottom: "var(--mantine-spacing-md)" }}>
        <Group gap="sm" align="center">
          <IconChecks size={22} />
          <Title order={2}>{app?.name ?? "App"} — ASO Check</Title>
        </Group>
        <Text c="dimmed" size="sm" mt={4}>
          A score per country with the fixes that gain most, and a check of
          every synced locale: empty fields, length, wasted characters and bad
          links.
        </Text>
      </div>

      <QueryError query={auditQuery} what="the audit" />
      {auditQuery.isLoading ? (
        <Group justify="center" py="xl">
          <Loader />
        </Group>
      ) : auditQuery.isLoadingError ? null : (
        <Stack gap="sm">
          <Group gap="md" wrap="wrap">
            <Paper withBorder p="xs" px="md">
              <Group gap="xs">
                <IconAlertCircle size={16} color="var(--mantine-color-red-6)" />
                <Text size="sm">{summary?.errors ?? 0} errors</Text>
              </Group>
            </Paper>
            <Paper withBorder p="xs" px="md">
              <Group gap="xs">
                <IconAlertTriangle
                  size={16}
                  color="var(--mantine-color-yellow-6)"
                />
                <Text size="sm">{summary?.warnings ?? 0} warnings</Text>
              </Group>
            </Paper>
            <Paper withBorder p="xs" px="md">
              <Group gap="xs">
                <IconInfoCircle size={16} color="var(--mantine-color-blue-6)" />
                <Text size="sm">{summary?.infos ?? 0} info</Text>
              </Group>
            </Paper>
            <Paper withBorder p="xs" px="md">
              <Text size="sm" c="dimmed">
                {summary?.locales_audited ?? 0} locales audited
              </Text>
            </Paper>
          </Group>

          {auditQuery.data && <ScoreSection audit={auditQuery.data} />}

          <PaidCoverageSection appId={appId} />

          <Paper withBorder p="xs">
            <Group gap="md" wrap="wrap" align="flex-end">
              <SegmentedControl
                size="xs"
                value={severity}
                onChange={(v) => setSeverity(v as typeof severity)}
                data={[
                  { value: "all", label: "All" },
                  { value: "error", label: "Errors" },
                  { value: "warning", label: "Warnings" },
                  { value: "info", label: "Info" },
                ]}
              />
              <Select
                size="xs"
                label="Locale"
                data={localeOptions}
                value={locale}
                onChange={(v) => setLocale(v ?? "any")}
                style={{ width: 160 }}
              />
              <Text c="dimmed" size="xs" mt="xl">
                {filtered.length} of {issues.length}
              </Text>
              {hiddenCount > 0 && (
                <Button
                  size="compact-xs"
                  variant="subtle"
                  onClick={() => setDismissed([])}
                >
                  Show {hiddenCount} hidden
                </Button>
              )}
            </Group>
          </Paper>

          <DataTable<AsoIssueOut>
            withTableBorder
            highlightOnHover
            striped
            records={filtered}
            idAccessor={(r) => `${r.code}-${r.locale}-${r.field}-${r.message}`}
            minHeight={filtered.length === 0 ? 200 : undefined}
            noRecordsText="Nothing flagged at this filter."
            columns={[
              {
                accessor: "severity",
                title: "Severity",
                width: 100,
                render: (r) => <SevBadge severity={r.severity} />,
              },
              {
                accessor: "locale",
                title: "Locale",
                width: 100,
                render: (r) =>
                  r.locale ? (
                    <Badge size="xs" variant="light" color="gray">
                      {r.locale}
                    </Badge>
                  ) : (
                    <Text size="xs" c="dimmed">
                      global
                    </Text>
                  ),
              },
              {
                accessor: "field",
                title: "Field",
                width: 140,
                render: (r) => (
                  <Text size="xs" c="dimmed">
                    {r.field ?? "—"}
                  </Text>
                ),
              },
              {
                accessor: "message",
                title: "Issue",
                render: (r) => (
                  <Stack gap={0}>
                    <Text size="sm">{r.message}</Text>
                    {r.suggestion && (
                      <Text size="xs" c="dimmed" mt={2}>
                        → {r.suggestion}
                      </Text>
                    )}
                  </Stack>
                ),
              },
              {
                accessor: "code",
                title: "Code",
                width: 140,
                render: (r) => (
                  <Text size="xs" c="dimmed" ff="monospace">
                    {r.code}
                  </Text>
                ),
              },
              {
                accessor: "dismiss",
                title: "",
                width: 50,
                render: (r) =>
                  canDismiss(r) && (
                    <Tooltip label="Hide this hint">
                      <ActionIcon
                        size="sm"
                        variant="subtle"
                        color="gray"
                        aria-label="Hide this hint"
                        onClick={() =>
                          setDismissed((known) => [...known, issueKey(r)])
                        }
                      >
                        <IconEyeOff size={14} />
                      </ActionIcon>
                    </Tooltip>
                  ),
              },
            ]}
          />
        </Stack>
      )}
    </Container>
  );
}
