import { useState } from "react";
import {
  Modal,
  Stack,
  TextInput,
  Group,
  Button,
  Checkbox,
  Alert,
  Text,
  Title,
  Badge,
  Progress,
  Divider,
  Loader,
} from "@mantine/core";
import {
  IconAlertCircle,
  IconCheck,
  IconRefresh,
  IconX,
} from "@tabler/icons-react";
import {
  useCloneOperations,
  useClonePreview,
  useCloneSubOrIAP,
  useRetryCloneOperation,
} from "@/lib/hooks";
import {
  earlierClone,
  failedStepCount,
  findUnfinishedOperation,
  retryLabel,
  unfinishedSummary,
} from "@/lib/cloneOperation";
import type {
  CloneOperationOut,
  CloneScope,
  CloneStepStatus,
} from "@/types";

interface SubscriptionTarget {
  kind: "subscription";
  subId: string;
  productId: string;
  name: string;
}

interface IAPTarget {
  kind: "iap";
  iapId: string;
  productId: string;
  name: string;
}

interface Props {
  appId: string;
  target: SubscriptionTarget | IAPTarget | null;
  opened: boolean;
  onClose: () => void;
}

const DEFAULT_SCOPE: CloneScope = {
  localizations: true,
  price_schedule: true,
  intro_offers: true,
  screenshot: true,
  auto_archive: false,
  group_availability: true,
};

function StepRow({ step }: { step: CloneStepStatus }) {
  const total = step.total ?? 0;
  const completed = step.completed ?? 0;
  const showProgress = total > 0 && step.status !== "skipped";
  const color =
    step.status === "done"
      ? "green"
      : step.status === "failed"
        ? "red"
        : step.status === "partial"
          ? "yellow"
          : step.status === "running"
            ? "blue"
            : step.status === "skipped"
              ? "gray"
              : "gray";
  return (
    <Stack gap={4}>
      <Group justify="space-between">
        <Text size="sm" fw={500}>
          {step.name}
        </Text>
        <Group gap="xs">
          {showProgress ? (
            <Text size="xs" c="dimmed">
              {completed}/{total}
            </Text>
          ) : null}
          <Badge color={color} variant="light" size="sm">
            {step.status}
          </Badge>
        </Group>
      </Group>
      {step.detail ? (
        <Text size="xs" c="dimmed">
          {step.detail}
        </Text>
      ) : null}
      {showProgress ? (
        <Progress value={total > 0 ? (completed / total) * 100 : 0} size="xs" />
      ) : null}
    </Stack>
  );
}

/** Mounted only while open: its state starts fresh each time, and nothing resets it in between. */
export default function CloneVersionBumpModal({
  appId,
  target,
  opened,
  onClose,
}: Props) {
  if (!opened || !target) return null;
  const sourceId = target.kind === "subscription" ? target.subId : target.iapId;
  return (
    <CloneDialog
      key={`${target.kind}-${sourceId}`}
      appId={appId}
      target={target}
      sourceId={sourceId}
      onClose={onClose}
    />
  );
}

interface CloneDialogProps {
  appId: string;
  target: SubscriptionTarget | IAPTarget;
  sourceId: string;
  onClose: () => void;
}

function CloneDialog({ appId, target, sourceId, onClose }: CloneDialogProps) {
  const targetKey =
    target.kind === "subscription"
      ? { kind: target.kind, subId: target.subId }
      : { kind: target.kind, iapId: target.iapId };
  const previewQuery = useClonePreview(appId, targetKey);
  const cloneMutation = useCloneSubOrIAP();
  const retryMutation = useRetryCloneOperation();
  const operationsQuery = useCloneOperations(appId);

  const [typedProductId, setTypedProductId] = useState<string | null>(null);
  const [newName, setNewName] = useState(target.name);
  const [scope, setScope] = useState<CloneScope>(DEFAULT_SCOPE);
  const [swapRevenuecat, setSwapRevenuecat] = useState(true);
  const [operation, setOperation] = useState<CloneOperationOut | null>(null);

  const preview = previewQuery.data;
  const newProductId =
    operation?.target_product_id ??
    typedProductId ??
    preview?.suggested_product_id ??
    "";
  const failedSteps = operation ? failedStepCount(operation) : 0;
  const retry = operation ? retryLabel(operation) : null;
  const busy = cloneMutation.isPending || retryMutation.isPending;

  const operations = operationsQuery.data ?? [];
  const unfinishedOperation = operation
    ? undefined
    : findUnfinishedOperation(operations, target.kind, sourceId);
  const earlier =
    operation || busy
      ? undefined
      : earlierClone(operations, target.kind, sourceId, newProductId.trim());

  const handleSubmit = () => {
    cloneMutation.mutate(
      {
        appId,
        target: targetKey,
        body: {
          new_product_id: newProductId,
          new_name: newName || null,
          scope,
          swap_revenuecat: swapRevenuecat,
        },
      },
      {
        onSuccess: (op) => setOperation(op),
      },
    );
  };

  const handleRetry = () => {
    if (!operation) return;
    retryMutation.mutate(
      { appId, opId: operation.id },
      { onSuccess: (op) => setOperation(op) },
    );
  };

  // Closing would drop the result of the running clone, and the form would invite a second one.
  const handleClose = () => {
    if (!busy) onClose();
  };

  return (
    <Modal
      opened
      onClose={handleClose}
      withCloseButton={!busy}
      title={
        <Group gap="sm">
          <Title order={4}>Clone &amp; version-bump</Title>
          <Badge variant="light">{target.kind}</Badge>
        </Group>
      }
      size="lg"
      centered
    >
      <Stack gap="md">
        <Alert
          color="blue"
          icon={<IconAlertCircle size={16} />}
          variant="light"
          title="What this does"
        >
          Mints a new product with a fresh version suffix and copies the
          chosen scope from <code>{target.productId}</code>. Apple keeps
          existing subscribers on the old product. RevenueCat entitlements
          and packages stay the same — only the underlying productId
          changes.
        </Alert>

        {unfinishedOperation ? (
          <Alert
            color="yellow"
            icon={<IconAlertCircle size={16} />}
            variant="light"
            title={`Not finished: ${unfinishedOperation.target_product_id}`}
          >
            <Stack gap="xs" align="flex-start">
              <Text size="sm">
                {unfinishedSummary(unfinishedOperation)}
              </Text>
              <Button
                size="xs"
                variant="light"
                color="yellow"
                onClick={() => setOperation(unfinishedOperation)}
              >
                Open this operation
              </Button>
            </Stack>
          </Alert>
        ) : null}

        {previewQuery.isLoading ? (
          <Group>
            <Loader size="sm" />
            <Text size="sm">Loading source preview…</Text>
          </Group>
        ) : preview ? (
          <Stack gap={4}>
            <Group justify="space-between">
              <Text size="sm" c="dimmed">
                Source <code>{preview.source_product_id}</code>
              </Text>
              <Group gap="xs">
                <Badge variant="light">
                  {preview.locale_count} locales
                </Badge>
                <Badge variant="light">
                  {preview.priced_territory_count} prices
                </Badge>
                {preview.intro_offer_count > 0 ? (
                  <Badge variant="light" color="teal">
                    {preview.intro_offer_count} intro offers
                  </Badge>
                ) : null}
                {preview.has_screenshot ? (
                  <Badge variant="light" color="grape">
                    screenshot
                  </Badge>
                ) : null}
              </Group>
            </Group>
            {preview.revenuecat_connected ? (
              preview.revenuecat_old_product_found ? (
                <Text size="xs" c="dimmed">
                  RevenueCat: will add the new product to{" "}
                  {preview.revenuecat_attached_entitlements} entitlement(s) now.{" "}
                  {preview.revenuecat_attached_packages} package(s) change only
                  after Apple approves the new product.
                </Text>
              ) : (
                <Text size="xs" c="orange">
                  RevenueCat connected but old product wasn&apos;t found —
                  swap will be skipped.
                </Text>
              )
            ) : (
              <Text size="xs" c="dimmed">
                RevenueCat not connected for this app — only ASC will be
                touched.
              </Text>
            )}
          </Stack>
        ) : null}

        <TextInput
          label="New product ID"
          description="Apple's productId is immutable, so a new id is required."
          value={newProductId}
          onChange={(e) => setTypedProductId(e.currentTarget.value)}
          required
          disabled={!!operation || busy}
        />
        {earlier ? (
          <Alert
            color="yellow"
            icon={<IconAlertCircle size={16} />}
            variant="light"
            title={
              earlier.status === "done"
                ? `${newProductId} was already cloned`
                : `A clone to ${newProductId} has not reported back`
            }
          >
            <Text size="sm">
              {earlier.status === "done"
                ? "To clone again, enter another product ID."
                : "It may still be running. Check App Store Connect for the new product before you run it again."}
            </Text>
          </Alert>
        ) : null}
        <TextInput
          label="Display name"
          description="Defaults to the source name."
          value={newName}
          onChange={(e) => setNewName(e.currentTarget.value)}
          disabled={!!operation}
        />

        <Divider label="What to copy" labelPosition="left" />
        <Stack gap="xs">
          <Checkbox
            label="Localizations (name + description per locale)"
            checked={scope.localizations}
            onChange={(e) =>
              setScope((s) => ({
                ...s,
                localizations: e.currentTarget.checked,
              }))
            }
            disabled={!!operation}
          />
          <Checkbox
            label="Price schedule (price_point per territory)"
            checked={scope.price_schedule}
            onChange={(e) =>
              setScope((s) => ({
                ...s,
                price_schedule: e.currentTarget.checked,
              }))
            }
            disabled={!!operation}
          />
          {target.kind === "subscription" ? (
            <Checkbox
              label="Introductory offers"
              checked={scope.intro_offers}
              onChange={(e) =>
                setScope((s) => ({
                  ...s,
                  intro_offers: e.currentTarget.checked,
                }))
              }
              disabled={!!operation}
            />
          ) : null}
          {target.kind === "subscription" ? (
            <Checkbox
              label="Group availability + family sharing flag"
              checked={scope.group_availability}
              onChange={(e) =>
                setScope((s) => ({
                  ...s,
                  group_availability: e.currentTarget.checked,
                }))
              }
              disabled={!!operation}
            />
          ) : null}
          <Checkbox
            label="Review screenshot + notes"
            checked={scope.screenshot}
            onChange={(e) =>
              setScope((s) => ({
                ...s,
                screenshot: e.currentTarget.checked,
              }))
            }
            disabled={!!operation}
          />
          <Checkbox
            label="Auto-archive old product (remove from sale)"
            description="Existing subscribers are unaffected — only new sign-ups are blocked."
            checked={scope.auto_archive}
            onChange={(e) =>
              setScope((s) => ({
                ...s,
                auto_archive: e.currentTarget.checked,
              }))
            }
            disabled={!!operation}
          />
          {preview?.revenuecat_connected ? (
            <Checkbox
              label="Update RevenueCat (swap attached products)"
              checked={swapRevenuecat}
              onChange={(e) => setSwapRevenuecat(e.currentTarget.checked)}
              disabled={!!operation}
            />
          ) : null}
        </Stack>

        {operation ? (
          <>
            <Divider
              label={
                <Group gap="xs">
                  <Text size="sm" fw={600}>
                    Operation #{operation.id}
                  </Text>
                  <Badge
                    color={
                      operation.status === "done"
                        ? "green"
                        : operation.status === "partial"
                          ? "yellow"
                          : operation.status === "failed"
                            ? "red"
                            : "gray"
                    }
                    variant="filled"
                  >
                    {operation.status}
                  </Badge>
                </Group>
              }
              labelPosition="left"
            />
            <Stack gap="md">
              <Stack gap="xs">
                <Text size="xs" c="dimmed" tt="uppercase">
                  ASC
                </Text>
                {operation.asc_steps.map((s) => (
                  <StepRow key={s.name} step={s} />
                ))}
              </Stack>
              {operation.revenuecat_steps.length > 0 ? (
                <Stack gap="xs">
                  <Text size="xs" c="dimmed" tt="uppercase">
                    RevenueCat
                  </Text>
                  {operation.revenuecat_steps.map((s) => (
                    <StepRow key={s.name} step={s} />
                  ))}
                </Stack>
              ) : null}
            </Stack>
            {operation.error_log.length > 0 ? (
              <Alert
                color={failedSteps > 0 ? "red" : "yellow"}
                icon={
                  failedSteps > 0 ? (
                    <IconX size={16} />
                  ) : (
                    <IconAlertCircle size={16} />
                  )
                }
                variant="light"
                title={`${operation.error_log.length} ${failedSteps > 0 ? "error(s)" : "warning(s)"}`}
              >
                <Stack gap={2}>
                  {operation.error_log.slice(0, 6).map((err, i) => (
                    <Text size="xs" key={i} ff="monospace">
                      {err}
                    </Text>
                  ))}
                </Stack>
              </Alert>
            ) : null}
          </>
        ) : null}

        {busy ? (
          <Text size="sm" c="dimmed">
            This can take several minutes. The dialog stays open to show the result.
          </Text>
        ) : null}
        <Group justify="space-between">
          <Button variant="subtle" onClick={handleClose} disabled={busy}>
            Close
          </Button>
          {operation == null ? (
            <Button
              onClick={handleSubmit}
              loading={cloneMutation.isPending}
              disabled={
                !newProductId ||
                operationsQuery.isLoading ||
                earlier?.status === "done"
              }
              leftSection={<IconCheck size={16} />}
            >
              Run clone
            </Button>
          ) : retry ? (
            <Button
              onClick={handleRetry}
              loading={retryMutation.isPending}
              leftSection={<IconRefresh size={16} />}
              color="yellow"
            >
              {retry}
            </Button>
          ) : (
            <Button onClick={handleClose} color="green">
              Done
            </Button>
          )}
        </Group>
      </Stack>
    </Modal>
  );
}
