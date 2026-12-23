import { useState } from "react";
import {
  ActionIcon,
  Button,
  FileInput,
  Group,
  Modal,
  Paper,
  Skeleton,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
  Tooltip,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { useDisclosure } from "@mantine/hooks";
import {
  IconPlugConnected,
  IconPlus,
  IconTrash,
  IconUpload,
} from "@tabler/icons-react";
import QueryError from "@/components/QueryError";
import {
  useCreatePlayCredential,
  useDeletePlayCredential,
  usePlayCredentials,
  useTestPlayCredential,
} from "@/lib/play-hooks";
import type { PlayCredential } from "@/types";

interface FormValues {
  name: string;
  key_file: File | null;
}

export default function PlayCredentialsSection() {
  const [addOpened, { open: openAdd, close: closeAdd }] = useDisclosure(false);
  const [toDelete, setToDelete] = useState<PlayCredential | null>(null);
  const credentialsQuery = usePlayCredentials();
  const { data: credentials, isLoading } = credentialsQuery;
  const createMutation = useCreatePlayCredential();
  const deleteMutation = useDeletePlayCredential();
  const testMutation = useTestPlayCredential();

  const form = useForm<FormValues>({
    initialValues: { name: "", key_file: null },
    validate: {
      name: (value) => (value.trim() ? null : "Name is required"),
      key_file: (value) => (value ? null : "JSON key file is required"),
    },
  });

  const closeForm = () => {
    closeAdd();
    form.reset();
  };

  const handleCreate = (values: FormValues) => {
    if (!values.key_file) return;
    createMutation.mutate(
      { name: values.name.trim(), key_file: values.key_file },
      { onSuccess: closeForm },
    );
  };

  return (
    <Stack mt="xl">
      <Group justify="space-between">
        <div>
          <Title order={2}>Google Play Credentials</Title>
          <Text c="dimmed" size="sm" mt={4}>
            Service account keys for your Android apps.
          </Text>
        </div>
        <Button leftSection={<IconPlus size={16} />} onClick={openAdd}>
          Add Google Play Key
        </Button>
      </Group>

      <QueryError query={credentialsQuery} what="your Google Play keys" />
      {isLoading ? (
        <Skeleton height={80} />
      ) : credentialsQuery.isLoadingError ? null : !credentials || credentials.length === 0 ? (
        <Paper withBorder p="lg" ta="center">
          <Text c="dimmed" size="sm">
            No Google Play keys yet.
          </Text>
        </Paper>
      ) : (
        <Paper withBorder>
          <Table striped highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Service account</Table.Th>
                <Table.Th>Apps</Table.Th>
                <Table.Th ta="right">Actions</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {credentials.map((credential) => (
                <Table.Tr key={credential.id}>
                  <Table.Td>
                    <Text fw={500}>{credential.name}</Text>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm">{credential.client_email}</Text>
                  </Table.Td>
                  <Table.Td>{credential.apps_count}</Table.Td>
                  <Table.Td>
                    <Group gap="xs" justify="flex-end">
                      <Tooltip label="Test connection">
                        <ActionIcon
                          aria-label="Test connection"
                          variant="light"
                          onClick={() => testMutation.mutate(credential.id)}
                          loading={
                            testMutation.isPending &&
                            testMutation.variables === credential.id
                          }
                        >
                          <IconPlugConnected size={16} />
                        </ActionIcon>
                      </Tooltip>
                      <Tooltip label="Delete key">
                        <ActionIcon
                          aria-label="Delete key"
                          variant="light"
                          color="red"
                          onClick={() => setToDelete(credential)}
                        >
                          <IconTrash size={16} />
                        </ActionIcon>
                      </Tooltip>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Paper>
      )}

      <Modal opened={addOpened} onClose={closeForm} title="Add Google Play Key">
        <form onSubmit={form.onSubmit(handleCreate)}>
          <Stack>
            <Text size="sm" c="dimmed">
              Create a service account in Google Cloud Console, enable the
              Google Play Android Developer API and the Google Play Developer
              Reporting API, then invite its email in Play Console under Users
              and permissions.
            </Text>
            <TextInput
              label="Name"
              placeholder="My Play key"
              withAsterisk
              {...form.getInputProps("name")}
            />
            <FileInput
              label="Service account key"
              placeholder="Select .json file"
              accept=".json,application/json"
              withAsterisk
              leftSection={<IconUpload size={16} />}
              {...form.getInputProps("key_file")}
            />
            <Group justify="flex-end">
              <Button variant="subtle" onClick={closeForm}>
                Cancel
              </Button>
              <Button type="submit" loading={createMutation.isPending}>
                Add Key
              </Button>
            </Group>
          </Stack>
        </form>
      </Modal>

      <Modal
        opened={toDelete !== null}
        onClose={() => setToDelete(null)}
        title="Delete Google Play Key"
        size="sm"
      >
        <Stack>
          <Text size="sm">
            Delete &quot;{toDelete?.name}&quot;? This also removes{" "}
            {toDelete?.apps_count} app(s) and their change history from ASO
            Light. Nothing changes on Google Play.
          </Text>
          <Group justify="flex-end">
            <Button variant="subtle" onClick={() => setToDelete(null)}>
              Cancel
            </Button>
            <Button
              color="red"
              loading={deleteMutation.isPending}
              onClick={() =>
                toDelete &&
                deleteMutation.mutate(toDelete, {
                  onSettled: () => setToDelete(null),
                })
              }
            >
              Delete
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
