import { useEffect, useMemo, useRef, useState } from "react";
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
import {
  LOCALE_OPTIONS,
  localeWithCode,
} from "@/components/metadata/localeLabel";
import {
  isComplete,
  mergeRows,
  removedRows,
  sendableEdits,
  type EditableRow,
  type LocalizationEdits,
  type LocalizationText,
} from "@/components/pricing/localizationRows";
import { confirmAction } from "@/lib/confirm";
import type { ProductTextsResult, ProductTextsSave } from "@/lib/productTexts";
import { dropSaved } from "@/lib/unsavedEdits";
import type { Localization, LocalizationCreate } from "@/types";

/** Mount one per product (`key`): unsaved edits belong to it. */
interface LocalizationEditorProps {
  localizations: Localization[];
  onSave: (
    save: ProductTextsSave,
    onSaved: (result: ProductTextsResult) => void,
  ) => void;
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
  const sendable = sendableEdits(edits);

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
    change: Partial<LocalizationText>,
  ) =>
    setEdits((prev) => ({
      ...prev,
      [locale]: { ...(prev[locale] ?? { name, description }), ...change },
    }));

  const removed = removedRows(localizations, edits);

  const save = (toDelete: Localization[]) => {
    const hasTextEdits = Object.values(sendable).some((text) => text !== null);
    const items = rows.filter(isComplete).map((r) => ({
      locale: r.locale,
      name: r.name.trim(),
      description: r.description.trim(),
    }));
    // Refused texts stay unsaved; a language Apple did not delete shows up again.
    const removals = Object.fromEntries(
      Object.entries(sendable).filter(([, text]) => text === null),
    );
    onSave(
      { saved: localizations, items: hasTextEdits ? items : [], removed: toDelete },
      ({ failed }) =>
        setEdits((current) => dropSaved(current, failed ? removals : sendable)),
    );
  };

  // A refetch can land while the question is open: send the current texts, delete only what was named.
  const latestSave = useRef(save);
  useEffect(() => {
    latestSave.current = save;
  });

  const handleSave = () => {
    if (removed.length === 0) {
      save([]);
      return;
    }
    confirmAction({
      title: "Delete product texts",
      message:
        `Saving also deletes these languages in App Store Connect: ` +
        `${removed.map(({ locale }) => localeWithCode(locale)).join(", ")}. ` +
        `This cannot be undone.`,
      confirmLabel: "Save and delete",
      destructive: true,
      onConfirm: () => latestSave.current(removed),
    });
  };

  const [jsonOpened, { open: openJson, close: closeJson }] =
    useDisclosure(false);
  const [jsonValue, setJsonValue] = useState("");
  const [jsonError, setJsonError] = useState("");

  const handleJsonImport = () => {
    try {
      const parsed = JSON.parse(jsonValue);
      const items: LocalizationCreate[] = [];

      // Support both array and object formats
      // Array: [{"locale":"en-US","name":"...","description":"..."}]
      // Object: {"en-US":{"name":"...","description":"..."}}
      if (Array.isArray(parsed)) {
        for (const item of parsed) {
          if (item.locale && isComplete(item)) {
            items.push(item);
          }
        }
      } else if (typeof parsed === "object") {
        for (const [locale, val] of Object.entries(parsed)) {
          const v = val as LocalizationText;
          if (isComplete(v)) {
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
  };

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
              disabled={isLoading}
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
                Object.keys(sendable).length === 0 ||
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
