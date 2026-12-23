import { Alert, Button, Group, Text } from "@mantine/core";
import { IconAlertCircle } from "@tabler/icons-react";
import type { UseQueryResult } from "@tanstack/react-query";

import { apiErrorMessage } from "@/lib/api";

type FailableQuery = Pick<
  UseQueryResult,
  "isError" | "isLoadingError" | "error" | "refetch" | "isFetching"
>;

/** Stands in for a table's "nothing here" text; the reason is in the QueryError above it. */
export const NOT_LOADED = "Could not be loaded";

/** Renders nothing while the query is fine. Hide the empty state on `isLoadingError`. */
export default function QueryError({
  query,
  what,
}: {
  query: FailableQuery;
  what: string;
}) {
  if (!query.isError) return null;
  const neverLoaded = query.isLoadingError;
  return (
    <Alert
      color={neverLoaded ? "red" : "yellow"}
      icon={<IconAlertCircle size={16} />}
      title={`Could not ${neverLoaded ? "load" : "refresh"} ${what}`}
      my="xs"
    >
      <Group justify="space-between">
        <Text size="sm">
          {apiErrorMessage(query.error, "The server could not be reached or had a problem.")}
          {!neverLoaded && " What you see may be out of date."}
        </Text>
        <Button
          size="xs"
          variant="light"
          color={neverLoaded ? "red" : "yellow"}
          loading={query.isFetching}
          onClick={() => query.refetch()}
        >
          Try again
        </Button>
      </Group>
    </Alert>
  );
}
