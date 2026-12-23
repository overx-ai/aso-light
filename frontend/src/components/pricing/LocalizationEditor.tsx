import { useState, useCallback, useMemo } from "react";
import {
  Paper,
  Stack,
  Group,
  Button,
  Text,
  TextInput,
  Textarea,
  Select,
  Badge,
  ActionIcon,
  Table,
  Modal,
  JsonInput,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import {
  IconPlus,
  IconTrash,
  IconDeviceFloppy,
  IconCode,
} from "@tabler/icons-react";
import { LOCALE_OPTIONS } from "@/components/metadata/localeLabel";
import {
  mergeRows,
  type EditableRow,
  type LocalizationEdits,
} from "@/components/pricing/localizationRows";
import { dropSaved } from "@/lib/unsavedEdits";
import type { Localization, LocalizationCreate } from "@/types";

/** Mount one per product (`key`): unsaved edits belong to it. */
interface LocalizationEditorProps {
  localizations: Localization[];
  onSave: (items: LocalizationCreate[], onSaved: () => void) => void;
  isSaving: boolean;
  isLoading: boolean;
}

export default function LocalizationEditor({
  localizations,
  onSave,
  isSaving,
  isLoading,
}: LocalizationEditorProps) {
  const [edits, setEdits] = useState<LocalizationEdits>({});
  const rows = useMemo(
    () => mergeRows(localizations, edits),
    [localizations, edits],
  );
  const dirty = Object.keys(edits).length > 0;

  const usedLocales = new Set(rows.map((r) => r.locale));
  const availableLocales = LOCALE_OPTIONS.filter(
    (l) => !usedLocales.has(l.value),
  );

  const isSaved = (locale: string) =>
    localizations.some((l) => l.locale === locale);

  const clearEdit = (locale: string) =>
    setEdits(({ [locale]: _, ...rest }) => rest);

  const handleAddLocale = (locale: string | null) => {
    if (!locale) return;
    if (isSaved(locale)) {
      clearEdit(locale);
    } else {
      setEdits((prev) => ({ ...prev, [locale]: { name: "", description: "" } }));
    }
  };

  const handleRemoveRow = (locale: string) => {
    if (isSaved(locale)) setEdits((prev) => ({ ...prev, [locale]: null }));
    else clearEdit(locale);
  };

  const handleFieldChange = (
    { locale, name, description }: EditableRow,
    change: Partial<Pick<EditableRow, "name" | "description">>,
  ) =>
    setEdits((prev) => ({
      ...prev,
      [locale]: { ...(prev[locale] ?? { name, description }), ...change },
    }));

  const handleSave = () => {
    const items = rows
      .filter((r) => r.name.trim() && r.description.trim())
      .map((r) => ({
        locale: r.locale,
        name: r.name.trim(),
        description: r.description.trim(),
      }));
    // A row without a name or description is not sent, so its text stays unsaved.
    const unsent = new Set(
      rows.map((r) => r.locale).filter((l) => !items.some((i) => i.locale === l)),
    );
    const sent = Object.fromEntries(
      Object.entries(edits).filter(([locale]) => !unsent.has(locale)),
    );
    onSave(items, () => setEdits((current) => dropSaved(current, sent)));
  };

  const [jsonOpened, { open: openJson, close: closeJson }] =
    useDisclosure(false);
  const [jsonValue, setJsonValue] = useState("");
  const [jsonError, setJsonError] = useState("");

  const handleJsonImport = useCallback(() => {
    try {
      const parsed = JSON.parse(jsonValue);
      const items: LocalizationCreate[] = [];

      // Support both array and object formats
      // Array: [{"locale":"en-US","name":"...","description":"..."}]
      // Object: {"en-US":{"name":"...","description":"..."}}
      if (Array.isArray(parsed)) {
        for (const item of parsed) {
          if (item.locale && item.name && item.description) {
            items.push(item);
          }
        }
      } else if (typeof parsed === "object") {
        for (const [locale, val] of Object.entries(parsed)) {
          const v = val as { name?: string; description?: string };
          if (v.name && v.description) {
            items.push({
              locale,
              name: v.name,
              description: v.description,
            });
          }
        }
      }

      if (items.length === 0) {
        setJsonError("No valid localizations found in JSON.");
        return;
      }

      setEdits((prev) => ({
        ...prev,
        ...Object.fromEntries(
          items.map(({ locale, name, description }) => [
            locale,
            { name, description },
          ]),
        ),
      }));
      setJsonError("");
      closeJson();
      setJsonValue("");
    } catch {
      setJsonError("Invalid JSON.");
    }
  }, [jsonValue, closeJson]);

  return (
    <>
      <Modal
        opened={jsonOpened}
        onClose={closeJson}
        title="Import from JSON"
        size="lg"
      >
        <Stack gap="sm">
          <Text size="xs" c="dimmed">
            Array or object format:
          </Text>
          <Text size="xs" c="dimmed" style={{ fontFamily: "monospace" }}>
            {`[{"locale":"en-US","name":"...","description":"..."}]`}
          </Text>
          <Text size="xs" c="dimmed" style={{ fontFamily: "monospace" }}>
            {`{"en-US":{"name":"...","description":"..."}}`}
          </Text>
          <JsonInput
            value={jsonValue}
            onChange={setJsonValue}
            placeholder="Paste JSON here..."
            autosize
            minRows={8}
            maxRows={20}
            validationError={jsonError || undefined}
            formatOnBlur
          />
          <Group justify="flex-end">
            <Button variant="subtle" onClick={closeJson}>
              Cancel
            </Button>
            <Button onClick={handleJsonImport} disabled={!jsonValue.trim()}>
              Import
            </Button>
          </Group>
        </Stack>
      </Modal>

    <Paper withBorder p="md" radius="md">
      <Stack gap="md">
        <Group justify="space-between">
          <Group gap="xs">
            <Text fw={600} size="sm">
              Localizations
            </Text>
            <Badge size="sm" variant="light">
              {rows.length}
            </Badge>
          </Group>
          <Group gap="xs">
            <Button
              size="xs"
              variant="light"
              color="gray"
              leftSection={<IconCode size={14} />}
              onClick={openJson}
            >
              JSON
            </Button>
            <Select
              placeholder="Add locale..."
              data={availableLocales}
              onChange={handleAddLocale}
              value={null}
              searchable
              size="xs"
              w={200}
              leftSection={<IconPlus size={14} />}
            />
            <Button
              size="xs"
              leftSection={<IconDeviceFloppy size={14} />}
              onClick={handleSave}
              loading={isSaving}
              disabled={
                !dirty ||
                rows.length === 0 ||
                rows.some((r) => r.name.length > 30 || r.description.length > 55)
              }
            >
              Save All
            </Button>
          </Group>
        </Group>

        {rows.length === 0 && !isLoading ? (
          <Text size="sm" c="dimmed" ta="center" py="lg">
            No localizations yet. Add a locale to get started.
          </Text>
        ) : (
          <Table highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th w={100}>Locale</Table.Th>
                <Table.Th w={250}>Name</Table.Th>
                <Table.Th>Description</Table.Th>
                <Table.Th w={40} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {rows.map((row) => (
                <Table.Tr key={row.locale}>
                  <Table.Td>
                    <Badge
                      size="sm"
                      variant={row.isNew ? "outline" : "light"}
                      color={row.isNew ? "blue" : "gray"}
                    >
                      {row.locale}
                    </Badge>
                  </Table.Td>
                  <Table.Td>
                    <TextInput
                      size="xs"
                      placeholder="Display name"
                      value={row.name}
                      onChange={(e) =>
                        handleFieldChange(row, { name: e.currentTarget.value })
                      }
                      error={row.name.length > 30 ? `${row.name.length}/30` : undefined}
                      maxLength={30}
                    />
                  </Table.Td>
                  <Table.Td>
                    <Textarea
                      size="xs"
                      placeholder="Description (max 55 chars)"
                      value={row.description}
                      onChange={(e) =>
                        handleFieldChange(row, {
                          description: e.currentTarget.value,
                        })
                      }
                      error={row.description.length > 55 ? `${row.description.length}/55` : undefined}
                      autosize
                      minRows={1}
                      maxRows={3}
                    />
                  </Table.Td>
                  <Table.Td>
                    <ActionIcon
                      size="sm"
                      variant="subtle"
                      color="red"
                      onClick={() => handleRemoveRow(row.locale)}
                    >
                      <IconTrash size={14} />
                    </ActionIcon>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Stack>
    </Paper>
    </>
  );
}
