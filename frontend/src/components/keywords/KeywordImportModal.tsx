import { useMemo, useState } from "react";
import {
  Alert,
  Button,
  FileButton,
  Group,
  List,
  Modal,
  Select,
  Stack,
  Text,
  Textarea,
} from "@mantine/core";
import { IconFileText } from "@tabler/icons-react";

import { useCrossLocalization, useImportKeywords } from "@/lib/hooks";

import { MAX_IMPORT_ROWS, parseKeywordImport } from "./keywordImport";

const SHOWN_PROBLEMS = 10;
const DEFAULT_STORE = "US";

interface KeywordImportModalProps {
  appId: string;
  opened: boolean;
  onClose: () => void;
}

export default function KeywordImportModal({
  appId,
  opened,
  onClose,
}: KeywordImportModalProps) {
  const [text, setText] = useState("");
  const [store, setStore] = useState(DEFAULT_STORE);
  const importMutation = useImportKeywords();
  const { data: storefrontLocales } = useCrossLocalization();
  const stores = useMemo(
    () => [
      ...new Set([
        DEFAULT_STORE,
        ...(storefrontLocales ?? []).map((e) => e.territory_code),
      ]),
    ],
    [storefrontLocales],
  );
  const { rows, unreadable } = useMemo(
    () => parseKeywordImport(text, store),
    [text, store],
  );
  const tooMany = rows.length > MAX_IMPORT_ROWS;
  const result = importMutation.data;

  const change = (next: string) => {
    importMutation.reset();
    setText(next);
  };

  const close = () => {
    if (importMutation.isPending) return;
    importMutation.reset();
    setText("");
    onClose();
  };

  return (
    <Modal
      opened={opened}
      onClose={close}
      title="Import keywords"
      size="lg"
    >
      <Stack gap="md">
        <Text size="sm" c="dimmed">
          Paste keywords separated by commas or lines, or a CSV whose first line
          names its columns: keyword, store, popularity, difficulty, rank, date
          (2026-12-31).
          Importing the same keywords again changes nothing.
        </Text>
        <Textarea
          label="Keywords or CSV"
          placeholder={"sleep timer, white noise\nmeditation"}
          value={text}
          onChange={(e) => change(e.currentTarget.value)}
          autosize
          minRows={6}
          maxRows={14}
          disabled={importMutation.isPending}
        />
        <Group justify="space-between" align="flex-end">
          <Select
            label="Store, if a row names none"
            data={stores}
            searchable
            allowDeselect={false}
            value={store}
            onChange={(value) => {
              importMutation.reset();
              setStore(value ?? DEFAULT_STORE);
            }}
            disabled={importMutation.isPending}
          />
          <FileButton
            accept=".csv,.tsv,.txt,text/csv,text/plain"
            onChange={(file) => void file?.text().then(change)}
          >
            {(props) => (
              <Button
                {...props}
                variant="light"
                leftSection={<IconFileText size={14} />}
                disabled={importMutation.isPending}
              >
                Choose a CSV file
              </Button>
            )}
          </FileButton>
        </Group>

        {tooMany && (
          <Alert color="yellow">
            {rows.length} rows are too many for one import. Import up to{" "}
            {MAX_IMPORT_ROWS} at a time.
          </Alert>
        )}
        {unreadable.length > 0 && (
          <Alert color="yellow">
            Left out, because a number or date cannot be read: line{" "}
            {unreadable.slice(0, SHOWN_PROBLEMS).join(", ")}
            {unreadable.length > SHOWN_PROBLEMS && " and more"}.
          </Alert>
        )}
        {result && (
          <Alert color={result.skipped.length > 0 ? "yellow" : "green"}>
            {result.added} added, {result.updated} updated, {result.unchanged}{" "}
            unchanged, {result.skipped.length} skipped.
            {result.skipped.length > 0 && (
              <List size="sm" mt="xs">
                {result.skipped.slice(0, SHOWN_PROBLEMS).map((s) => (
                  <List.Item key={s.row}>
                    {s.keyword.trim() || `Row ${s.row}`}: {s.reason}
                  </List.Item>
                ))}
                {result.skipped.length > SHOWN_PROBLEMS && (
                  <List.Item>
                    and {result.skipped.length - SHOWN_PROBLEMS} more
                  </List.Item>
                )}
              </List>
            )}
          </Alert>
        )}

        <Group justify="flex-end">
          <Button variant="default" onClick={close} disabled={importMutation.isPending}>
            {result ? "Close" : "Cancel"}
          </Button>
          {!result && (
            <Button
              onClick={() => importMutation.mutate({ appId, rows })}
              loading={importMutation.isPending}
              disabled={rows.length === 0 || tooMany}
            >
              Import {rows.length} {rows.length === 1 ? "keyword" : "keywords"}
            </Button>
          )}
        </Group>
      </Stack>
    </Modal>
  );
}
