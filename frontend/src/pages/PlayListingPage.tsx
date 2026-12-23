import { useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import { useParams } from "react-router-dom";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Container,
  FileInput,
  Group,
  Image,
  Loader,
  Modal,
  SimpleGrid,
  Stack,
  Tabs,
  Text,
  Textarea,
  TextInput,
  Title,
} from "@mantine/core";
import {
  IconAlertTriangle,
  IconLanguage,
  IconPlus,
  IconUpload,
} from "@tabler/icons-react";
import QueryError from "@/components/QueryError";
import CharLimitCounter from "@/components/metadata/CharLimitCounter";
import {
  applyTranslation,
  buildListingChanges,
  currentFields,
  EMPTY_LISTING,
  exceedsLimits,
  PLAY_TEXT_FIELDS,
  toListingMap,
  type ListingMap,
} from "@/components/play/listingDraft";
import { apiErrorMessage } from "@/lib/api";
import { dropSaved } from "@/lib/unsavedEdits";
import {
  isConflict,
  usePlayApps,
  usePlayImages,
  usePlayListing,
  useReplacePlayImages,
  useTranslatePlayListing,
  useUpdatePlayListing,
} from "@/lib/play-hooks";
import type { PlayImageType, PlayListingFields } from "@/types";

const MAX_IMAGE_MB = 15;
const MAX_IMAGE_BYTES = MAX_IMAGE_MB * 1024 * 1024;

interface ImageTypeOption {
  type: PlayImageType;
  label: string;
}

const IMAGE_TYPES: ImageTypeOption[] = [
  { type: "icon", label: "Icon" },
  { type: "featureGraphic", label: "Feature graphic" },
  { type: "phoneScreenshots", label: "Phone screenshots" },
  { type: "sevenInchScreenshots", label: "7-inch tablet screenshots" },
  { type: "tenInchScreenshots", label: "10-inch tablet screenshots" },
  { type: "tvScreenshots", label: "TV screenshots" },
  { type: "tvBanner", label: "TV banner" },
  { type: "wearScreenshots", label: "Wear OS screenshots" },
];

function HoldForReview({
  hold,
  onChange,
}: {
  hold: boolean;
  onChange: (hold: boolean) => void;
}) {
  return (
    <>
      <Text size="sm">
        Changes go to Google review. Publishing may also submit other changes
        pending in Play Console.
      </Text>
      <Checkbox
        label="Hold — I will send it for review from Play Console"
        checked={hold}
        onChange={(e) => onChange(e.currentTarget.checked)}
      />
    </>
  );
}

function ReplaceImagesModal({
  appId,
  language,
  imageType,
  onClose,
}: {
  appId: number;
  language: string;
  imageType: ImageTypeOption | null;
  onClose: () => void;
}) {
  const [files, setFiles] = useState<File[]>([]);
  const [hold, setHold] = useState(false);
  const replace = useReplacePlayImages(appId);
  const tooLarge = files.filter((f) => f.size > MAX_IMAGE_BYTES);

  const close = () => {
    setFiles([]);
    setHold(false);
    onClose();
  };

  return (
    <Modal
      opened={imageType !== null}
      onClose={close}
      title={`Replace ${imageType?.label ?? ""} (${language})`}
    >
      <Stack>
        <FileInput
          label="New images"
          placeholder="Select images"
          accept="image/png,image/jpeg"
          multiple
          leftSection={<IconUpload size={16} />}
          value={files}
          onChange={setFiles}
          error={
            tooLarge.length > 0
              ? `Larger than ${MAX_IMAGE_MB} MB: ${tooLarge.map((f) => f.name).join(", ")}`
              : undefined
          }
        />
        <Alert color="orange" icon={<IconAlertTriangle size={16} />}>
          The current {imageType?.label.toLowerCase()} are replaced and cannot
          be restored from here.
        </Alert>
        <HoldForReview hold={hold} onChange={setHold} />
        <Group justify="flex-end">
          <Button variant="subtle" onClick={close}>
            Cancel
          </Button>
          <Button
            color="red"
            disabled={files.length === 0 || tooLarge.length > 0}
            loading={replace.isPending}
            onClick={() =>
              imageType &&
              replace.mutate(
                {
                  language,
                  imageType: imageType.type,
                  files,
                  sendForReview: !hold,
                },
                { onSuccess: close },
              )
            }
          >
            Replace images
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function PlayImagesSection({
  appId,
  language,
}: {
  appId: number;
  language: string;
}) {
  const imagesQuery = usePlayImages(appId, language);
  const { data, isLoading } = imagesQuery;
  const [replacing, setReplacing] = useState<ImageTypeOption | null>(null);

  if (isLoading) return <Loader size="sm" />;
  if (imagesQuery.isLoadingError) {
    return <QueryError query={imagesQuery} what="the images" />;
  }

  return (
    <Stack>
      <QueryError query={imagesQuery} what="the images" />
      {IMAGE_TYPES.map((entry) => {
        const images = data?.images[entry.type] ?? [];
        return (
          <Card key={entry.type} withBorder padding="sm">
            <Group justify="space-between" mb="xs">
              <Text fw={600} size="sm">
                {entry.label} ({images.length})
              </Text>
              <Button
                size="xs"
                variant="light"
                leftSection={<IconUpload size={14} />}
                onClick={() => setReplacing(entry)}
              >
                Replace
              </Button>
            </Group>
            {images.length > 0 && (
              <SimpleGrid cols={{ base: 3, sm: 5, md: 8 }} spacing="xs">
                {images.map((img) => (
                  <Image
                    key={img.id}
                    src={img.url}
                    alt={entry.label}
                    radius="sm"
                    fit="contain"
                    h={120}
                  />
                ))}
              </SimpleGrid>
            )}
          </Card>
        );
      })}
      <ReplaceImagesModal
        appId={appId}
        language={language}
        imageType={replacing}
        onClose={() => setReplacing(null)}
      />
    </Stack>
  );
}

export default function PlayListingPage() {
  const { id } = useParams<{ id: string }>();
  return <PlayListingEditor key={id} appId={Number(id)} />;
}

function PlayListingEditor({ appId }: { appId: number }) {
  const { data: apps } = usePlayApps();
  const listingQuery = usePlayListing(appId);
  const { data, isLoading } = listingQuery;
  const update = useUpdatePlayListing(appId);
  const translate = useTranslatePlayListing(appId);

  const [edits, setEdits] = useState<ListingMap>({});
  const [selected, setSelected] = useState<string | null>(null);
  const [newLocale, setNewLocale] = useState("");
  const [publishOpen, setPublishOpen] = useState(false);
  const [hold, setHold] = useState(false);

  const loaded = useMemo(() => toListingMap(data?.listings ?? []), [data]);
  const latestLoaded = useRef(loaded);
  useEffect(() => {
    latestLoaded.current = loaded;
  }, [loaded]);
  const languages = useMemo(
    () => [...new Set([...Object.keys(loaded), ...Object.keys(edits)])],
    [loaded, edits],
  );
  const changes = useMemo(
    () => buildListingChanges(loaded, edits),
    [loaded, edits],
  );

  const defaultLanguage = data?.default_language ?? null;
  const current = selected ?? defaultLanguage ?? languages[0] ?? null;
  const valuesOf = (language: string) =>
    currentFields(edits, loaded, language);
  const values = current ? valuesOf(current) : EMPTY_LISTING;
  const overLimit = changes.some((c) => exceedsLimits(c.after));

  const setField = (field: keyof PlayListingFields, value: string) => {
    if (!current) return;
    setEdits((prev) => ({
      ...prev,
      [current]: { ...currentFields(prev, loaded, current), [field]: value },
    }));
  };

  const discard = (language: string) => {
    setEdits(({ [language]: _, ...rest }) => rest);
    if (!loaded[language]) setSelected(null);
  };

  const addLocale = () => {
    const code = newLocale.trim();
    if (!code) return;
    if (!languages.includes(code)) {
      setEdits((prev) => ({ ...prev, [code]: EMPTY_LISTING }));
    }
    setSelected(code);
    setNewLocale("");
  };

  const translateField = (field: (typeof PLAY_TEXT_FIELDS)[number]) => {
    if (!current || !defaultLanguage) return;
    const replaces = valuesOf(current)[field.key];
    translate.mutate(
      {
        text: valuesOf(defaultLanguage)[field.key],
        source_language: defaultLanguage,
        target_language: current,
        field_kind: field.kind,
      },
      {
        onSuccess: ({ text }) =>
          setEdits((prev) =>
            applyTranslation(prev, latestLoaded.current, {
              language: current,
              field: field.key,
              replaces,
              text,
            }),
          ),
      },
    );
  };

  const reload = async () => {
    setEdits({});
    update.reset();
    await listingQuery.refetch();
  };

  const publish = () =>
    update.mutate(
      { changes, send_for_review: !hold },
      {
        onSuccess: () => {
          setEdits((latest) => dropSaved(latest, edits));
          setPublishOpen(false);
          setHold(false);
        },
        onError: () => setPublishOpen(false),
      },
    );

  if (isLoading) return <Loader />;
  if (listingQuery.isLoadingError) {
    return <QueryError query={listingQuery} what="the Google Play listing" />;
  }

  const appName = apps?.find((a) => a.id === appId)?.name;
  const isDirty = (language: string) =>
    changes.some((c) => c.language === language);
  const translatingKind = translate.isPending
    ? translate.variables?.field_kind
    : undefined;

  return (
    <Container size="lg">
      <Group justify="space-between" mb="lg">
        <div>
          <Title order={2}>Store listing</Title>
          {appName && (
            <Text c="dimmed" size="sm" mt={4}>
              {appName} on Google Play
            </Text>
          )}
        </div>
        <Button
          disabled={changes.length === 0 || overLimit}
          onClick={() => setPublishOpen(true)}
        >
          Publish{changes.length > 0 ? ` (${changes.length})` : ""}
        </Button>
      </Group>

      <QueryError query={listingQuery} what="the Google Play listing" />
      {isConflict(update.error) && (
        <Alert
          color="orange"
          icon={<IconAlertTriangle size={16} />}
          mb="md"
          title="The live listing changed"
        >
          <Stack gap="xs" align="flex-start">
            <Text size="sm">
              {apiErrorMessage(
                update.error,
                "The listing changed since you loaded it.",
              )}
            </Text>
            <Button size="xs" loading={listingQuery.isFetching} onClick={reload}>
              Reload the live listing (discards your edits)
            </Button>
          </Stack>
        </Alert>
      )}

      <Group align="flex-end" mb="md">
        <TextInput
          label="Add locale"
          placeholder="de-DE"
          value={newLocale}
          onChange={(e) => setNewLocale(e.currentTarget.value)}
          onKeyDown={(e) => e.key === "Enter" && addLocale()}
        />
        <Button
          variant="light"
          leftSection={<IconPlus size={16} />}
          onClick={addLocale}
          disabled={!newLocale.trim()}
        >
          Add locale
        </Button>
      </Group>

      {current === null ? (
        <Text c="dimmed">No listings yet. Add a locale to start.</Text>
      ) : (
        <Tabs value={current} onChange={setSelected}>
          <Tabs.List mb="md">
            {languages.map((language) => (
              <Tabs.Tab key={language} value={language}>
                {language}
                {language === defaultLanguage ? " (default)" : ""}
                {isDirty(language) ? " •" : ""}
              </Tabs.Tab>
            ))}
          </Tabs.List>

          <Stack>
            {PLAY_TEXT_FIELDS.map((field) => {
              const props = {
                label: (
                  <Group gap="xs">
                    {field.label}
                    <CharLimitCounter
                      value={values[field.key]}
                      limit={field.limit}
                    />
                  </Group>
                ),
                value: values[field.key],
                onChange: (
                  e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>,
                ) => setField(field.key, e.currentTarget.value),
                rightSectionWidth: 110,
                rightSection: current !== defaultLanguage &&
                  defaultLanguage && (
                    <Button
                      size="compact-xs"
                      variant="subtle"
                      leftSection={<IconLanguage size={14} />}
                      loading={translatingKind === field.kind}
                      disabled={
                        !valuesOf(defaultLanguage)[field.key] ||
                        translate.isPending
                      }
                      onClick={() => translateField(field)}
                    >
                      Translate
                    </Button>
                  ),
              };
              return field.key === "full_description" ? (
                <Textarea key={field.key} autosize minRows={8} {...props} />
              ) : (
                <TextInput key={field.key} {...props} />
              );
            })}
            <TextInput
              label="Promo video URL"
              placeholder="https://www.youtube.com/watch?v=…"
              value={values.video}
              onChange={(e) => setField("video", e.currentTarget.value)}
            />
            {edits[current] && (
              <Group>
                <Button
                  variant="subtle"
                  color="gray"
                  onClick={() => discard(current)}
                >
                  {loaded[current] ? "Discard edits" : "Remove new locale"}
                </Button>
              </Group>
            )}
          </Stack>

          <Title order={3} mt="xl" mb="md">
            Images ({current})
          </Title>
          {loaded[current] ? (
            <PlayImagesSection appId={appId} language={current} />
          ) : (
            <Text c="dimmed" size="sm">
              Publish this locale before adding images.
            </Text>
          )}
        </Tabs>
      )}

      <Modal
        opened={publishOpen}
        onClose={() => setPublishOpen(false)}
        title="Publish store listing"
      >
        <Stack>
          <Text size="sm">
            Locales to publish: {changes.map((c) => c.language).join(", ")}
          </Text>
          <HoldForReview hold={hold} onChange={setHold} />
          <Group justify="flex-end">
            <Button variant="subtle" onClick={() => setPublishOpen(false)}>
              Cancel
            </Button>
            <Button loading={update.isPending} onClick={publish}>
              {hold ? "Save without review" : "Publish"}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Container>
  );
}
