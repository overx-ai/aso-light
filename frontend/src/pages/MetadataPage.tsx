import { useState } from "react";
import { useParams } from "react-router-dom";
import {
  Alert,
  Center,
  Container,
  Loader,
  Stack,
  Tabs,
} from "@mantine/core";
import { IconAlertCircle, IconLanguage, IconList } from "@tabler/icons-react";
import QueryError from "@/components/QueryError";
import {
  useApp,
  useAppMetadata,
  useSyncMetadata,
} from "@/lib/hooks";
import MetadataHeader from "@/components/metadata/MetadataHeader";
import LocaleEditor from "@/components/metadata/LocaleEditor";
import MetadataGrid from "@/components/metadata/MetadataGrid";
import BulkFanoutDrawer from "@/components/metadata/BulkFanoutDrawer";
import EmptyState from "@/components/metadata/EmptyState";

type ActiveTab = "single" | "grid";

export default function MetadataPage() {
  const { id } = useParams<{ id: string }>();
  const appId = Number(id);

  // useApp() expects a string; we coerce on the way in to keep the rest of
  // the metadata hooks numeric (matches their declared signatures).
  const { data: app } = useApp(id ?? "");
  const metadataQuery = useAppMetadata(appId);
  const { data: snapshot, isLoading } = metadataQuery;
  const sync = useSyncMetadata();

  const [activeTab, setActiveTab] = useState<ActiveTab>("single");
  const [selectedLocale, setSelectedLocale] = useState<string | null>(null);
  const [bulkOpen, setBulkOpen] = useState(false);

  if (!Number.isFinite(appId) || appId <= 0) {
    return (
      <Container size="xl">
        <Alert color="red" icon={<IconAlertCircle size={16} />}>
          Invalid app id.
        </Alert>
      </Container>
    );
  }

  if (isLoading) {
    return (
      <Container size="xl">
        <Center mih={200}>
          <Loader />
        </Center>
      </Container>
    );
  }

  // With a snapshot in hand the editor stays mounted: it holds unsaved text.
  if (metadataQuery.isLoadingError) {
    return (
      <Container size="xl">
        <QueryError query={metadataQuery} what="the metadata" />
      </Container>
    );
  }

  if (snapshot == null) {
    return (
      <Container size="xl">
        <QueryError query={metadataQuery} what="the metadata" />
        <EmptyState
          onSync={() => sync.mutate(appId)}
          loading={sync.isPending}
        />
      </Container>
    );
  }

  return (
    <Container size="xl">
      <Stack gap="md">
        <MetadataHeader
          app={app}
          state={snapshot.state}
          syncing={sync.isPending}
          onSync={() => sync.mutate(appId)}
        />
        <QueryError query={metadataQuery} what="the metadata" />
        <Tabs
          value={activeTab}
          onChange={(v) => setActiveTab((v as ActiveTab) ?? "single")}
        >
          <Tabs.List>
            <Tabs.Tab value="single" leftSection={<IconLanguage size={16} />}>
              Single locale
            </Tabs.Tab>
            <Tabs.Tab value="grid" leftSection={<IconList size={16} />}>
              All locales (grid)
            </Tabs.Tab>
          </Tabs.List>
          <Tabs.Panel value="single">
            <LocaleEditor
              appId={appId}
              snapshot={snapshot}
              selectedLocale={selectedLocale}
              onSelectLocale={setSelectedLocale}
            />
          </Tabs.Panel>
          <Tabs.Panel value="grid">
            <MetadataGrid
              appId={appId}
              snapshot={snapshot}
              onRowClick={(loc) => {
                setSelectedLocale(loc);
                setActiveTab("single");
              }}
              onOpenBulk={() => setBulkOpen(true)}
            />
          </Tabs.Panel>
        </Tabs>
        <BulkFanoutDrawer
          appId={appId}
          snapshot={snapshot}
          opened={bulkOpen}
          onClose={() => setBulkOpen(false)}
        />
      </Stack>
    </Container>
  );
}
