import { useState } from "react";
import { useParams, Link } from "react-router-dom";
import {
  Container,
  Title,
  Text,
  Stack,
  Paper,
  TextInput,
  PasswordInput,
  Button,
  Group,
  Alert,
  Select,
  Skeleton,
  Anchor,
  Badge,
} from "@mantine/core";
import {
  IconAlertCircle,
  IconCheck,
  IconExternalLink,
  IconKey,
  IconTrash,
} from "@tabler/icons-react";
import QueryError from "@/components/QueryError";
import { confirmAction } from "@/lib/confirm";
import {
  appProblem,
  credentialRequest,
  type CredentialForm,
} from "@/lib/revenueCatSave";
import { dropSaved } from "@/lib/unsavedEdits";
import {
  useRevenueCatCredential,
  useSaveRevenueCatCredential,
  useDeleteRevenueCatCredential,
  useTestRevenueCatCredential,
  useRevenueCatApps,
} from "@/lib/hooks";

export default function RevenueCatSettingsPage() {
  const { id = "" } = useParams<{ id: string }>();
  return <RevenueCatSettings key={id} appId={id} />;
}

function RevenueCatSettings({ appId }: { appId: string }) {
  const credQuery = useRevenueCatCredential(appId);
  const saveMutation = useSaveRevenueCatCredential();
  const deleteMutation = useDeleteRevenueCatCredential();
  const testMutation = useTestRevenueCatCredential();
  const appsQuery = useRevenueCatApps(appId);

  const [edits, setEdits] = useState<Partial<CredentialForm>>({});
  const edit = (change: Partial<CredentialForm>) =>
    setEdits((prev) => ({ ...prev, ...change }));
  const form: CredentialForm = {
    name: credQuery.data?.name ?? "",
    projectId: credQuery.data?.project_id ?? "",
    rcAppId: credQuery.data?.rc_app_id ?? null,
    secretKey: "",
    ...edits,
  };
  const { name, projectId, rcAppId, secretKey } = form;

  const handleSave = () => {
    saveMutation.mutate(
      { appId, request: credentialRequest(form, edits) },
      {
        onSuccess: () => {
          setEdits((current) => dropSaved(current, edits));
          testMutation.reset();
        },
      },
    );
  };

  const handleTest = () => testMutation.mutate({ appId });

  const handleDisconnect = () => {
    confirmAction({
      title: "Disconnect RevenueCat",
      message: `Disconnect "${credQuery.data?.name}" from this app? The saved API key is deleted, and clones no longer update RevenueCat.`,
      confirmLabel: "Disconnect",
      destructive: true,
      onConfirm: () =>
        deleteMutation.mutate(
          { appId },
          {
            onSuccess: () => {
              setEdits({});
              testMutation.reset();
            },
          },
        ),
    });
  };

  const isConnected = !!credQuery.data;
  const apps = appsQuery.data ?? [];
  const appError = appProblem(rcAppId, appsQuery.data);

  return (
    <Container size="md" py="md">
      <Stack gap="lg">
        <Group justify="space-between" align="flex-end">
          <div>
            <Title order={2}>RevenueCat</Title>
            <Text c="dimmed" size="sm">
              Connect this app to a RevenueCat project so version-bump
              clones can swap entitlements automatically.
            </Text>
          </div>
          {isConnected ? (
            <Badge size="lg" color="green" variant="light">
              Connected
            </Badge>
          ) : credQuery.isLoadingError ? null : (
            <Badge size="lg" color="gray" variant="light">
              Not connected
            </Badge>
          )}
        </Group>

        {isConnected ? (
          <Anchor
            component={Link}
            to={`/apps/${appId}/revenuecat/entitlements`}
            size="sm"
          >
            Manage entitlements, offerings & packages →
          </Anchor>
        ) : null}

        <Paper withBorder p="md" radius="md">
          <Stack gap="md">
            <QueryError query={credQuery} what="the RevenueCat connection" />
            {credQuery.isLoading ? (
              <Skeleton height={200} />
            ) : credQuery.isLoadingError ? null : (
              <>
                <TextInput
                  label="Display name"
                  placeholder="e.g. Production project"
                  value={name}
                  onChange={(e) => edit({ name: e.currentTarget.value })}
                />
                <TextInput
                  label="Project ID"
                  description="Find under RevenueCat dashboard → Project settings."
                  placeholder="proj_xxx"
                  value={projectId}
                  onChange={(e) => edit({ projectId: e.currentTarget.value })}
                  required
                />
                <PasswordInput
                  label="Secret API key"
                  description={
                    isConnected
                      ? "Leave blank to keep the existing key. Otherwise enter a new v2 secret key."
                      : "Generate under RevenueCat → API keys → V2 (secret)."
                  }
                  placeholder={isConnected ? "•••••••• (unchanged)" : "sk_..."}
                  leftSection={<IconKey size={16} />}
                  value={secretKey}
                  onChange={(e) => edit({ secretKey: e.currentTarget.value })}
                  required={!isConnected}
                />
                {isConnected ? (
                  <QueryError query={appsQuery} what="the apps of this project" />
                ) : null}
                {!isConnected ? null : apps.length > 0 ? (
                  <Select
                    label="RevenueCat App"
                    description="The store-app this project tracks (matches your bundle id on RC's side)."
                    data={apps.map((a) => ({
                      value: a.id,
                      label: a.name ? `${a.name} (${a.id})` : a.id,
                    }))}
                    value={rcAppId}
                    onChange={(v) => edit({ rcAppId: v })}
                    error={appError}
                    clearable
                  />
                ) : (
                  <TextInput
                    label="RevenueCat App ID"
                    description="Copy from RC → Project → Apps."
                    value={rcAppId ?? ""}
                    onChange={(e) =>
                      edit({ rcAppId: e.currentTarget.value || null })
                    }
                    error={appError}
                    disabled={appsQuery.isLoading}
                  />
                )}

                {testMutation.data ? (
                  <Alert
                    icon={
                      testMutation.data.success ? (
                        <IconCheck size={16} />
                      ) : (
                        <IconAlertCircle size={16} />
                      )
                    }
                    color={testMutation.data.success ? "green" : "red"}
                    variant="light"
                  >
                    {testMutation.data.message}
                  </Alert>
                ) : null}

                <Group justify="space-between">
                  <Group gap="xs">
                    <Button
                      onClick={handleSave}
                      loading={saveMutation.isPending}
                      disabled={!projectId.trim() || (!isConnected && !secretKey.trim())}
                    >
                      {isConnected ? "Save changes" : "Connect"}
                    </Button>
                    <Button
                      variant="subtle"
                      onClick={handleTest}
                      loading={testMutation.isPending}
                      disabled={!isConnected}
                      leftSection={<IconExternalLink size={16} />}
                    >
                      Test connection
                    </Button>
                  </Group>
                  {isConnected ? (
                    <Button
                      color="red"
                      variant="subtle"
                      leftSection={<IconTrash size={16} />}
                      onClick={handleDisconnect}
                      loading={deleteMutation.isPending}
                    >
                      Disconnect
                    </Button>
                  ) : null}
                </Group>
              </>
            )}
          </Stack>
        </Paper>
      </Stack>
    </Container>
  );
}
