import { memo, useDeferredValue, useMemo, useState } from "react";
import {
  Paper,
  Text,
  TextInput,
  Group,
  Stack,
  Badge,
  ScrollArea,
  Table,
  Loader,
} from "@mantine/core";
import { IconSearch, IconCheck } from "@tabler/icons-react";
import { useTerritories } from "@/lib/hooks";
import type { CrossLocalizationEntry } from "@/types";

interface CrossLocalizationMatrixProps {
  data: CrossLocalizationEntry[];
  isLoading: boolean;
}

interface TerritoryRow {
  code: string;
  name: string;
  locales: Set<string>;
}

// Thousands of cells: memoized so that typing in the search field stays fast.
const MatrixTable = memo(function MatrixTable({
  rows,
  columns,
}: {
  rows: TerritoryRow[];
  columns: string[];
}) {
  return (
    <Table striped highlightOnHover withTableBorder stickyHeader>
      <Table.Thead>
        <Table.Tr>
          <Table.Th
            style={{
              position: "sticky",
              left: 0,
              background: "var(--mantine-color-body)",
              zIndex: 1,
              minWidth: 160,
            }}
          >
            Territory
          </Table.Th>
          {columns.map((locale) => (
            <Table.Th
              key={locale}
              style={{
                textAlign: "center",
                minWidth: 70,
                fontSize: "var(--mantine-font-size-xs)",
                whiteSpace: "nowrap",
              }}
            >
              {locale}
            </Table.Th>
          ))}
        </Table.Tr>
      </Table.Thead>
      <Table.Tbody>
        {rows.map((row) => (
          <Table.Tr key={row.code}>
            <Table.Td
              style={{
                position: "sticky",
                left: 0,
                background: "var(--mantine-color-body)",
                zIndex: 1,
              }}
            >
              <Group gap={6}>
                <Text fw={600} size="sm">
                  {row.code}
                </Text>
                <Text size="xs" c="dimmed">
                  {row.name}
                </Text>
              </Group>
            </Table.Td>
            {columns.map((locale) => {
              const isIndexed = row.locales.has(locale);
              return (
                <Table.Td
                  key={locale}
                  style={{
                    textAlign: "center",
                    background: isIndexed
                      ? "var(--mantine-color-green-0)"
                      : undefined,
                  }}
                >
                  {isIndexed && (
                    <IconCheck
                      size={14}
                      color="var(--mantine-color-green-6)"
                    />
                  )}
                </Table.Td>
              );
            })}
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  );
});

export default function CrossLocalizationMatrix({
  data,
  isLoading,
}: CrossLocalizationMatrixProps) {
  const [search, setSearch] = useState("");

  const deferredSearch = useDeferredValue(search);
  const { data: territoryList } = useTerritories();

  const { rows, columns } = useMemo(() => {
    const localesByTerritory = new Map<string, Set<string>>();
    const storefrontCount = new Map<string, number>();
    for (const { territory_code, locale, is_indexed } of data) {
      if (!is_indexed) continue;
      const listed = localesByTerritory.get(territory_code) ?? new Set();
      localesByTerritory.set(territory_code, listed.add(locale));
      storefrontCount.set(locale, (storefrontCount.get(locale) ?? 0) + 1);
    }
    const names = new Map(territoryList?.map((t) => [t.code, t.name]));
    return {
      rows: Array.from(localesByTerritory, ([code, locales]) => ({
        code,
        name: names.get(code) ?? "",
        locales,
      })).sort((a, b) => a.code.localeCompare(b.code)),
      columns: Array.from(storefrontCount)
        .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
        .map(([locale]) => locale),
    };
  }, [data, territoryList]);

  const { visibleRows, visibleColumns } = useMemo(() => {
    const query = deferredSearch.trim().toLowerCase();
    if (!query) return { visibleRows: rows, visibleColumns: columns };
    const matching = rows.filter(
      (r) =>
        r.code.toLowerCase().includes(query) ||
        r.name.toLowerCase().includes(query) ||
        Array.from(r.locales).some((l) => l.toLowerCase() === query),
    );
    return {
      visibleRows: matching,
      visibleColumns: columns.filter((l) =>
        matching.some((r) => r.locales.has(l)),
      ),
    };
  }, [rows, columns, deferredSearch]);

  if (isLoading) {
    return (
      <Paper withBorder p="xl" ta="center" radius="md">
        <Loader size="sm" />
      </Paper>
    );
  }

  if (data.length === 0) {
    return (
      <Paper withBorder p="xl" ta="center" radius="md">
        <Text c="dimmed" size="sm">
          No cross-localization data available.
        </Text>
      </Paper>
    );
  }

  return (
    <Stack gap="md">
      <Group justify="space-between">
        <TextInput
          placeholder="Search territory or locale..."
          leftSection={<IconSearch size={16} />}
          value={search}
          onChange={(e) => setSearch(e.currentTarget.value)}
          style={{ maxWidth: 300 }}
          size="sm"
        />
        <Group gap="xs">
          <Badge color="green" variant="light" size="sm">
            <IconCheck size={10} />
          </Badge>
          <Text size="xs" c="dimmed">
            = Apple lists the language for this storefront
          </Text>
        </Group>
      </Group>

      <Paper withBorder radius="md">
        <ScrollArea.Autosize mah="70vh">
          <MatrixTable rows={visibleRows} columns={visibleColumns} />
        </ScrollArea.Autosize>
      </Paper>

      <Text size="xs" c="dimmed">
        {visibleRows.length} territories, {visibleColumns.length} locales.
        Apple calls these supported languages. It does not say that keywords are
        indexed for each one.
      </Text>
    </Stack>
  );
}
