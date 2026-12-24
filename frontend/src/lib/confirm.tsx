import { useEffect, useSyncExternalStore } from "react";
import { useLocation } from "react-router-dom";
import {
  Button,
  Group,
  Modal,
  Stack,
  Text,
  getDefaultZIndex,
} from "@mantine/core";

interface ConfirmRequest {
  title: string;
  message: string;
  /** Defaults to the title. */
  confirmLabel?: string;
  destructive?: boolean;
  onConfirm: () => void;
}

interface ConfirmState {
  opened: boolean;
  request: ConfirmRequest | null;
}

let state: ConfirmState = { opened: false, request: null };
const listeners = new Set<() => void>();

function setState(next: ConfirmState): void {
  state = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

// A question can also come from a finished request. It must not replace the one being answered,
// or a click meant for the first would confirm the second.
export function confirmAction(request: ConfirmRequest): void {
  if (state.opened) return;
  setState({ opened: true, request });
}

// The buttons stay clickable while the modal fades out, so only the first answer counts.
export function answerConfirm(confirmed: boolean): void {
  if (!state.opened) return;
  setState({ ...state, opened: false });
  if (confirmed) state.request?.onConfirm();
}

export function ConfirmDialog() {
  const { opened, request } = useSyncExternalStore(subscribe, () => state);
  const { key: locationKey } = useLocation();

  useEffect(() => () => answerConfirm(false), [locationKey]);

  // Every open Mantine modal closes on Escape through its own window listener. This one has to run
  // first to keep the modal or drawer below open, so mount ConfirmDialog before the pages.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || !state.opened) return;
      event.stopImmediatePropagation();
      answerConfirm(false);
    };
    window.addEventListener("keydown", onKeyDown, { capture: true });
    return () =>
      window.removeEventListener("keydown", onKeyDown, { capture: true });
  }, []);

  return (
    <Modal
      opened={opened}
      onClose={() => answerConfirm(false)}
      closeOnEscape={false}
      title={request?.title}
      closeButtonProps={{ "aria-label": "Cancel" }}
      size="sm"
      zIndex={getDefaultZIndex("popover")}
    >
      <Stack>
        <Text size="sm" style={{ whiteSpace: "pre-line" }}>
          {request?.message}
        </Text>
        <Group justify="flex-end">
          <Button
            variant="subtle"
            data-autofocus
            onClick={() => answerConfirm(false)}
          >
            Cancel
          </Button>
          <Button
            color={request?.destructive ? "red" : undefined}
            onClick={() => answerConfirm(true)}
          >
            {request?.confirmLabel ?? request?.title}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
