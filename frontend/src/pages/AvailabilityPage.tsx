import { useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import {
  Alert,
  Anchor,
  Badge,
  Button,
  Container,
  Group,
  Paper,
  Stack,
  Switch,
  Text,
  TextInput,
  Title,
  Tooltip,
  ActionIcon,
} from "@mantine/core";
import {
  IconAlertCircle,
  IconCircleCheck,
  IconCircleX,
  IconDeviceFloppy,
  IconRotate,
  IconSearch,
} from "@tabler/icons-react";
import { DataTable, type DataTableSortStatus } from "mantine-datatable";
import QueryError, { NOT_LOADED } from "@/components/QueryError";
import {
  useAppAvailability,
  useApps,
  useUpdateAppAvailability,
} from "@/lib/hooks";
import { availabilityQuestion } from "@/lib/availabilityQuestion";
import { confirmAction } from "@/lib/confirm";
import { disabledCodes, unsavedSwitches } from "@/lib/unsavedEdits";
import type { TerritoryAvailability } from "@/types";

export default function AvailabilityPage() {
  const { id = "" } = useParams<{ id: string }>();
  return <AvailabilityForm key={id} appId={id} />;
}

function AvailabilityForm({ appId }: { appId: string }) {
  const { data: apps } = useApps();
  const app = apps?.find((a) => String(a.id) === appId);
  const ascAppUrl = app?.asc_app_id
    ? `https://appstoreconnect.apple.com/apps/${app.asc_app_id}`
    : "https://appstoreconnect.apple.com";

  const availabilityQuery = useAppAvailability(appId);
  const { data, isLoading, refetch, isFetching } = availabilityQuery;
  const update = useUpdateAppAvailability();

  const [switched, setSwitched] = useState<Record<string, boolean>>({});
  const [newTerritories, setNewTerritories] = useState<boolean | null>(null);
  const listed = useMemo(
    () => (data?.territories ?? []).filter((t) => t.listed),
    [data],
  );
  const disabled = useMemo(
    () => disabledCodes(listed, switched),
    [listed, switched],
  );
  const availableInNew =
    newTerritories ?? data?.available_in_new_territories ?? true;
  const [search, setSearch] = useState("");
  const [sortStatus, setSortStatus] = useState<
    DataTableSortStatus<TerritoryAvailability>
  >({ columnAccessor: "territory_name", direction: "asc" });

  const baselineDisabled = useMemo(
    () => disabledCodes(listed, {}),
    [listed],
  );

  const dirty = useMemo(() => {
    if (!data) return false;
    if (availableInNew !== data.available_in_new_territories) return true;
    if (disabled.size !== baselineDisabled.size) return true;
    for (const c of disabled) if (!baselineDisabled.has(c)) return true;
    return false;
  }, [data, disabled, availableInNew, baselineDisabled]);

  const switchAll = (available: boolean) =>
    setSwitched(
      Object.fromEntries(
        listed.map((t) => [t.territory_code, available]),
      ),
    );

  const handleReset = () => {
    setSwitched({});
    setNewTerritories(null);
  };

  const save = () =>
    update.mutate(
      {
        appId,
        data: {
          available_in_new_territories: availableInNew,
          disabled_territories: Array.from(disabled),
        },
      },
      {
        onSuccess: (result) => {
          setSwitched((current) => unsavedSwitches(result.territories, current));
          setNewTerritories((current) =>
            current === newTerritories ? null : current,
          );
        },
      },
    );

  const handleSave = () => {
    const question = availabilityQuestion(listed, disabled);
    if (!question) return save();
    confirmAction({
      title: "Turn off countries",
      message: question,
      destructive: true,
      onConfirm: save,
    });
  };

  const filteredRows = useMemo(() => {
    if (!data) return [] as TerritoryAvailability[];
    const q = search.trim().toLowerCase();
    let rows = data.territories.map((t) => ({
      ...t,
      available: t.listed && !disabled.has(t.territory_code),
    }));
    if (q) {
      rows = rows.filter(
        (r) =>
          r.territory_code.toLowerCase().includes(q) ||
          r.territory_name.toLowerCase().includes(q),
      );
    }
    const acc = sortStatus.columnAccessor as keyof TerritoryAvailability;
    rows = [...rows].sort((a, b) => {
      const av = a[acc];
      const bv = b[acc];
      if (typeof av === "boolean" && typeof bv === "boolean") {
        return av === bv ? 0 : av ? -1 : 1;
      }
      return String(av).localeCompare(String(bv));
    });
    if (sortStatus.direction === "desc") rows.reverse();
    return rows;
  }, [data, disabled, search, sortStatus]);

  const availableCount = listed.length - disabled.size;
  const disabledCount = disabled.size;
  const baseDisabledList = useMemo(
    () => Array.from(baselineDisabled).sort(),
    [baselineDisabled],
  );

  return (
    <Container size="xl">
      <Stack gap="md">
        <Group justify="space-between" align="flex-end">
          <div>
            <Title order={2}>App Availability</Title>
            {app && (
              <Text c="dimmed" size="sm">
                {app.name} · toggle which territories carry the app on the
                App Store.
              </Text>
            )}
          </div>
          <Group>
            <Tooltip label="Re-fetch from Apple">
              <ActionIcon
                variant="subtle"
                onClick={() => refetch()}
                loading={isFetching}
              >
                <IconRotate size={18} />
              </ActionIcon>
            </Tooltip>
            <Button
              variant="subtle"
              onClick={handleReset}
              disabled={!dirty || update.isPending}
            >
              Reset
            </Button>
            <Button
              leftSection={<IconDeviceFloppy size={16} />}
              color="green"
              onClick={handleSave}
              loading={update.isPending}
              disabled={!dirty || availableCount === 0}
            >
              Save changes
            </Button>
          </Group>
        </Group>

        <QueryError query={availabilityQuery} what="the availability from Apple" />

        {data && availableCount === 0 && (
          <Alert color="yellow" icon={<IconAlertCircle size={16} />}>
            At least one country has to be on to save. To take the app off sale
            everywhere, use{" "}
            <Anchor
              href={ascAppUrl}
              target="_blank"
              rel="noopener noreferrer"
              size="sm"
            >
              App Store Connect
            </Anchor>
            .
          </Alert>
        )}

        {data?.china_compliance && (
          <Alert
            color="yellow"
            icon={<IconAlertCircle size={16} />}
            title={`China mainland compliance: deadline ${data.china_compliance.deadline}`}
          >
            <Stack gap="xs">
              <Text size="sm">{data.china_compliance.message}</Text>
              {data.china_compliance.declarations.map((d) => (
                <Text size="sm" key={d.name}>
                  <strong>{d.name}</strong>. If you answer Yes:{" "}
                  {d.required_if_yes}
                </Text>
              ))}
              <Group gap="md">
                <Button
                  component="a"
                  href={ascAppUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  size="xs"
                  variant="default"
                >
                  Open App Store Connect
                </Button>
                <Anchor
                  href={data.china_compliance.help_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  size="sm"
                >
                  Apple's requirements
                </Anchor>
              </Group>
            </Stack>
          </Alert>
        )}

        <Paper withBorder p="md" radius="md">
          <Group justify="space-between" align="center">
            <Group gap="md">
              <Badge color="green" variant="light" size="lg">
                {availableCount} available
              </Badge>
              <Badge color="red" variant="light" size="lg">
                {disabledCount} disabled
              </Badge>
              {dirty && (
                <Badge color="yellow" variant="filled" size="lg">
                  Unsaved changes
                </Badge>
              )}
            </Group>
            <Group gap="xs">
              <Button
                size="xs"
                variant="light"
                color="green"
                onClick={() => switchAll(true)}
                disabled={disabledCount === 0}
              >
                Enable all
              </Button>
              <Button
                size="xs"
                variant="subtle"
                color="red"
                onClick={() => switchAll(false)}
                disabled={availableCount === 0}
              >
                Disable all
              </Button>
              <Switch
                label="Auto-enable new territories Apple adds"
                checked={availableInNew}
                disabled={!data}
                onChange={(e) => setNewTerritories(e.currentTarget.checked)}
              />
            </Group>
          </Group>
          {baseDisabledList.length > 0 && !dirty && (
            <Text size="xs" c="dimmed" mt="xs">
              Currently off: {baseDisabledList.join(", ")}
            </Text>
          )}
        </Paper>

        <Paper withBorder p="md" radius="md">
          <Stack gap="sm">
            <TextInput
              placeholder="Search territory by name or code..."
              value={search}
              onChange={(e) => setSearch(e.currentTarget.value)}
              leftSection={<IconSearch size={14} />}
              size="sm"
              w={300}
            />
            <DataTable
              minHeight={400}
              fetching={isLoading}
              noRecordsText={
                availabilityQuery.isLoadingError ? NOT_LOADED : "No countries found"
              }
              records={filteredRows}
              idAccessor="territory_code"
              sortStatus={sortStatus}
              onSortStatusChange={setSortStatus}
              striped
              highlightOnHover
              rowStyle={(row) =>
                row.available || !row.listed
                  ? undefined
                  : {
                      backgroundColor: "var(--mantine-color-red-0)",
                      borderLeft: "3px solid var(--mantine-color-red-6)",
                    }
              }
              columns={[
                {
                  accessor: "territory_code",
                  title: "Code",
                  sortable: true,
                  width: 80,
                },
                {
                  accessor: "territory_name",
                  title: "Territory",
                  sortable: true,
                },
                {
                  accessor: "available",
                  title: "Status",
                  sortable: true,
                  width: 150,
                  render: (row) =>
                    !row.listed ? (
                      <Tooltip label="Apple does not list this country for the app">
                        <Badge color="gray" variant="light">
                          Not available
                        </Badge>
                      </Tooltip>
                    ) : row.available ? (
                      <Badge
                        color="green"
                        variant="light"
                        leftSection={<IconCircleCheck size={12} />}
                      >
                        Available
                      </Badge>
                    ) : (
                      <Badge
                        color="red"
                        variant="filled"
                        leftSection={<IconCircleX size={12} />}
                      >
                        Disabled
                      </Badge>
                    ),
                },
                {
                  accessor: "_toggle",
                  title: "",
                  width: 110,
                  render: (row) =>
                    row.listed && (
                      <Button
                        size="xs"
                        variant={row.available ? "subtle" : "light"}
                        color={row.available ? "red" : "green"}
                        onClick={() =>
                          setSwitched((prev) => ({
                            ...prev,
                            [row.territory_code]: !row.available,
                          }))
                        }
                      >
                        {row.available ? "Disable" : "Enable"}
                      </Button>
                    ),
                },
              ]}
            />
          </Stack>
        </Paper>
      </Stack>
    </Container>
  );
}
