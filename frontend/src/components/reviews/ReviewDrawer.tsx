import { useEffect, useRef, useState } from "react";
import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Drawer,
  Divider,
  Group,
  Loader,
  Paper,
  Select,
  Stack,
  Text,
  Textarea,
  Tooltip,
} from "@mantine/core";
import { notifications } from "@mantine/notifications";
import {
  IconAlertCircle,
  IconLanguage,
  IconRefresh,
  IconSparkles,
  IconStar,
  IconStarFilled,
  IconTrash,
} from "@tabler/icons-react";
import QueryError from "@/components/QueryError";
import { answerConfirm, confirmAction } from "@/lib/confirm";
import {
  useCreateReply,
  useDeleteReply,
  useDraftReply,
  useReplyPending,
  useReview,
  useTranslateReview,
  useUpdateReply,
} from "@/lib/hooks";
import {
  REVIEW_THEME_DEFAULT_TONE,
  REVIEW_THEME_OPTIONS,
} from "@/lib/reviewThemes";
import type { ReplyTone, ReviewOut, ReviewTheme } from "@/types";

const RESPONSE_BODY_MAX_LEN = 5970;
const SOURCE_LOCALE_STORAGE_KEY = "metadata-source-locale";

interface ReviewDrawerProps {
  appId: number;
  reviewId: string | null;
  opened: boolean;
  onClose: () => void;
}

function StarRow({ rating }: { rating: number }) {
  return (
    <Group gap={2}>
      {[1, 2, 3, 4, 5].map((i) =>
        i <= rating ? (
          <IconStarFilled
            key={i}
            size={16}
            style={{ color: "var(--mantine-color-yellow-6)" }}
          />
        ) : (
          <IconStar key={i} size={16} style={{ color: "var(--mantine-color-gray-4)" }} />
        ),
      )}
    </Group>
  );
}

const TONE_OPTIONS: { value: ReplyTone; label: string }[] = [
  { value: "neutral", label: "Neutral" },
  { value: "apologetic", label: "Apologetic" },
  { value: "appreciative", label: "Appreciative" },
];

export default function ReviewDrawer({
  appId,
  reviewId,
  opened,
  onClose,
}: ReviewDrawerProps) {
  const reviewQuery = useReview(appId, reviewId);
  const { data: review, isLoading } = reviewQuery;

  return (
    <Drawer
      opened={opened}
      onClose={onClose}
      position="right"
      size="lg"
      title={
        review ? (
          <Group gap="xs">
            <StarRow rating={review.rating} />
            {review.territory && (
              <Badge size="sm" variant="light" color="gray">
                {review.territory}
              </Badge>
            )}
            {review.reviewer_nickname && (
              <Text size="sm" fw={500}>
                {review.reviewer_nickname}
              </Text>
            )}
          </Group>
        ) : (
          "Review"
        )
      }
    >
      <QueryError query={reviewQuery} what="the review" />
      {review ? (
        // The key drops the answer to a request that was started for another review.
        <ReviewContent key={review.id} appId={appId} review={review} />
      ) : isLoading ? (
        <Group justify="center" py="xl">
          <Loader />
        </Group>
      ) : reviewQuery.isLoadingError ? null : (
        <Text c="dimmed" size="sm">
          Pick a review to view.
        </Text>
      )}
    </Drawer>
  );
}

function ReviewContent({
  appId,
  review,
}: {
  appId: number;
  review: ReviewOut;
}) {
  const draftMutation = useDraftReply(appId);
  const translateMutation = useTranslateReview(appId);
  const createReply = useCreateReply(appId);
  const updateReply = useUpdateReply(appId);
  const deleteReply = useDeleteReply(appId);
  const replyPending = useReplyPending(appId, review.id);

  const existingResponse = review.response;
  const savedReply = existingResponse?.body ?? "";

  const [chosenTheme, setChosenTheme] = useState<ReviewTheme | null>(null);
  const [chosenTone, setChosenTone] = useState<ReplyTone | null>(null);
  const [typed, setTyped] = useState<string | null>(null);
  const latestTyped = useRef(typed);
  useEffect(() => {
    latestTyped.current = typed;
  }, [typed]);
  const [translation, setTranslation] = useState<string | null>(null);
  const [translationCached, setTranslationCached] = useState(false);

  const theme = chosenTheme ?? review.theme;
  const tone = chosenTone ?? REVIEW_THEME_DEFAULT_TONE[theme];
  const reply = typed ?? savedReply;
  const targetLocale =
    window.localStorage.getItem(SOURCE_LOCALE_STORAGE_KEY) ?? "en-US";

  // A refetch or a late AI draft can change the reply under an open question, whose action still
  // holds the old text and response id. Posting over a reply that has just appeared replaces it.
  useEffect(
    () => () => answerConfirm(false),
    [reply, existingResponse?.id, savedReply],
  );

  const onTranslate = () => {
    translateMutation.mutate(
      { reviewId: review.id, target_locale: targetLocale },
      {
        onSuccess: (out) => {
          setTranslation(out.translation);
          setTranslationCached(out.cached);
        },
      },
    );
  };

  const onDraft = () => {
    draftMutation.mutate(
      { reviewId: review.id, tone, theme },
      {
        onSuccess: (out) => {
          if (latestTyped.current === typed) {
            setTyped(out.suggestion);
            return;
          }
          notifications.show({
            title: "Draft not used",
            message: "The reply changed while the draft was being written.",
            color: "yellow",
          });
        },
      },
    );
  };

  const onThemeChange = (value: string | null) => {
    setChosenTheme((value as ReviewTheme | null) ?? "other");
    setChosenTone(null);
  };

  const overLimit = reply.length > RESPONSE_BODY_MAX_LEN;
  const dirty = savedReply !== reply;

  const reviewLabel = review.reviewer_nickname
    ? `the review by ${review.reviewer_nickname}`
    : "this review";

  const onSaved = () =>
    setTyped((current) => (current === typed ? null : current));

  const onSave = () => {
    if (!dirty || overLimit || reply.length === 0) return;
    if (existingResponse) {
      confirmAction({
        title: "Update reply",
        message: `Replace your reply to ${reviewLabel}? The new text is public on the App Store.`,
        onConfirm: () =>
          updateReply.mutate(
            {
              reviewId: review.id,
              responseId: existingResponse.id,
              body: reply,
            },
            { onSuccess: onSaved },
          ),
      });
    } else {
      confirmAction({
        title: "Post reply",
        message: `Post your reply to ${reviewLabel}? It is public on the App Store.`,
        onConfirm: () =>
          createReply.mutate(
            { reviewId: review.id, body: reply },
            { onSuccess: onSaved },
          ),
      });
    }
  };

  const onDelete = () => {
    if (!existingResponse) return;
    confirmAction({
      title: "Delete reply",
      message: `Delete your reply to ${reviewLabel}? The public reply is removed from the App Store.`,
      destructive: true,
      onConfirm: () =>
        deleteReply.mutate({
          reviewId: review.id,
          responseId: existingResponse.id,
        }),
    });
  };

  const charsLeft = RESPONSE_BODY_MAX_LEN - reply.length;
  let counterColor: "red" | "yellow" | "green" = "green";
  if (overLimit) counterColor = "red";
  else if (reply.length > RESPONSE_BODY_MAX_LEN * 0.9) counterColor = "yellow";

  return (
    <Stack gap="md">
      <Stack gap={4}>
        {review.title && (
          <Text fw={600} size="sm">
            {review.title}
          </Text>
        )}
        {review.body ? (
          <Text size="sm" style={{ whiteSpace: "pre-wrap" }}>
            {review.body}
          </Text>
        ) : (
          <Text size="sm" c="dimmed">
            (no review text)
          </Text>
        )}
        {review.created_date && (
          <Text size="xs" c="dimmed">
            {new Date(review.created_date).toLocaleString()}
          </Text>
        )}
      </Stack>

      {review.body && (
        <>
          <Divider />
          <Group justify="space-between">
            <Text size="xs" fw={600} c="dimmed" tt="uppercase">
              Translate
            </Text>
            <Group gap="xs">
              <Text size="xs" c="dimmed">
                → {targetLocale}
              </Text>
              <Tooltip label="Translate to your locale" withArrow>
                <ActionIcon
                  size="sm"
                  variant="subtle"
                  onClick={onTranslate}
                  loading={translateMutation.isPending}
                >
                  <IconLanguage size={14} />
                </ActionIcon>
              </Tooltip>
            </Group>
          </Group>
          {translation && (
            <Paper withBorder p="xs">
              <Text size="sm" style={{ whiteSpace: "pre-wrap" }}>
                {translation}
              </Text>
              <Text size="xs" c="dimmed" mt={4}>
                {translationCached ? "from cache" : "fresh"}
              </Text>
            </Paper>
          )}
        </>
      )}

      <Divider />

      <Stack gap="xs">
        <Group justify="space-between">
          <Text size="xs" fw={600} c="dimmed" tt="uppercase">
            Reply
          </Text>
          {existingResponse && (
            <Badge size="xs" color="green" variant="light">
              Already replied
            </Badge>
          )}
        </Group>

        <Group gap="xs">
          <Select
            data={REVIEW_THEME_OPTIONS}
            value={theme}
            onChange={onThemeChange}
            size="xs"
            style={{ flex: 1.2 }}
            label="Theme"
          />
          <Select
            data={TONE_OPTIONS}
            value={tone}
            onChange={(v) => setChosenTone((v as ReplyTone) ?? "neutral")}
            size="xs"
            style={{ flex: 1 }}
            label="Tone"
          />
          <Tooltip label="Suggest reply (Claude)" withArrow>
            <Button
              size="xs"
              variant="light"
              leftSection={<IconSparkles size={12} />}
              onClick={onDraft}
              loading={draftMutation.isPending}
              disabled={!review.body}
            >
              Suggest
            </Button>
          </Tooltip>
        </Group>

        <Textarea
          value={reply}
          onChange={(e) => setTyped(e.currentTarget.value)}
          autosize
          minRows={4}
          maxRows={16}
          placeholder="Type your reply here…"
          size="sm"
        />

        {existingResponse && dirty && (
          <Text size="xs" c="dimmed" style={{ whiteSpace: "pre-wrap" }}>
            Your current reply: {savedReply}
          </Text>
        )}

        <Group justify="space-between" gap="xs">
          <Badge size="xs" variant="light" color={counterColor}>
            {reply.length}/{RESPONSE_BODY_MAX_LEN}{" "}
            {overLimit ? "(over)" : `· ${charsLeft} left`}
          </Badge>
          <Group gap="xs">
            {existingResponse && (
              <Tooltip label="Delete reply" withArrow>
                <ActionIcon
                  size="md"
                  color="red"
                  variant="subtle"
                  onClick={onDelete}
                  loading={deleteReply.isPending}
                  disabled={replyPending}
                  aria-label="Delete reply"
                >
                  <IconTrash size={16} />
                </ActionIcon>
              </Tooltip>
            )}
            <Button
              size="xs"
              onClick={onSave}
              loading={replyPending && !deleteReply.isPending}
              disabled={
                replyPending || !dirty || overLimit || reply.length === 0
              }
              leftSection={<IconRefresh size={12} />}
            >
              {existingResponse ? "Update reply" : "Post reply"}
            </Button>
          </Group>
        </Group>

        {overLimit && (
          <Alert color="red" icon={<IconAlertCircle size={14} />} variant="light">
            Reply exceeds Apple's {RESPONSE_BODY_MAX_LEN}-character limit.
          </Alert>
        )}
      </Stack>
    </Stack>
  );
}
