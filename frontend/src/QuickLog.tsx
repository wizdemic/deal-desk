// The quick-log command bar (SPEC F0.3): press L anywhere, type shorthand, check the live
// preview, press Enter. The server parses; this component only shows what it says.

import {
  Alert,
  Badge,
  Button,
  Checkbox,
  Group,
  Kbd,
  Modal,
  Stack,
  Text,
  TextInput,
  Tooltip,
} from "@mantine/core";
import { useDebouncedValue, useHotkeys } from "@mantine/hooks";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  api,
  type QuickLogMatch,
  type QuickLogPreview,
  type QuickLogSaved,
  type QuickLogToken,
} from "./api";
import { useBroker } from "./broker";
import { EVENT_TYPES, PASS_REASONS, money } from "./format";

const EXAMPLE = '@ava #bluepine-sync msg out "sent the cohort sheet"';
const SYNTAX =
  "@buyer #deal call | msg | meeting | nda | offer:250k | pass:reason · in/out · " +
  'via:channel · q:topic · camp:name · "note"';

const TOKEN_COLORS: Record<QuickLogToken["kind"], string> = {
  buyer: "violet",
  deal: "blue",
  type: "green",
  direction: "gray",
  channel: "gray",
  topic: "cyan",
  campaign: "grape",
  note: "dark",
  unknown: "orange",
};

// What each reference looks like when typed, so picking a candidate can rewrite the text.
const PREFIX = { buyer: "@", deal: "#", campaign: "camp:" } as const;
type Ref = keyof typeof PREFIX;

export function QuickLog() {
  const [opened, setOpened] = useState(false);
  useHotkeys([["l", () => setOpened(true)]]); // ignored while typing in an input
  return (
    <>
      <Button size="xs" variant="default" onClick={() => setOpened(true)}>
        Log <Kbd ml={6} size="xs">L</Kbd>
      </Button>
      <Modal
        opened={opened}
        onClose={() => setOpened(false)}
        title="Quick-log"
        size="xl"
        transitionProps={{ duration: 0 }} // opened from the keyboard: appear instantly
      >
        {/* Mounted only while open, so every opening starts from a clean slate. */}
        {opened && <QuickLogForm onSaved={() => setOpened(false)} />}
      </Modal>
    </>
  );
}

function QuickLogForm({ onSaved }: { onSaved: () => void }) {
  const { broker } = useBroker();
  const queryClient = useQueryClient();
  const [text, setText] = useState("");
  const [createBuyer, setCreateBuyer] = useState(false);
  const [debounced] = useDebouncedValue(text, 150); // ask the server once typing pauses

  const preview = useQuery({
    queryKey: ["quicklog-preview", debounced],
    queryFn: () =>
      api<QuickLogPreview>("/quicklog/preview", { method: "POST", body: { text: debounced } }),
    enabled: debounced.trim() !== "",
    placeholderData: keepPreviousData, // keep showing the last preview while the next loads
  });
  const save = useMutation({
    mutationFn: () =>
      api<QuickLogSaved>("/quicklog", {
        method: "POST",
        brokerId: broker.id,
        body: { text, create_buyer: createBuyer },
      }),
    onSuccess: () => {
      queryClient.invalidateQueries(); // lists and deal pages now include the new event
      onSaved();
    },
  });

  // The preview's token positions only fit the text they were computed for.
  const current = preview.data && debounced === text && text.trim() !== "" ? preview.data : null;
  const canSave = current !== null && current.ok && (!current.creates_buyer || createBuyer);

  /** Swap the typed reference for a picked candidate, e.g. "@ava" → "@avalindqvist". */
  const pick = (ref: Ref, handle: string) => {
    const token = current?.tokens.find((t) => t.kind === ref);
    if (!token) return;
    setText(text.slice(0, token.start) + PREFIX[ref] + handle + text.slice(token.end));
  };

  return (
    <Stack>
      <TextInput
        data-autofocus
        placeholder={EXAMPLE}
        value={text}
        onChange={(event) => setText(event.currentTarget.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && canSave && !save.isPending) save.mutate();
        }}
        description={SYNTAX}
      />
      {current && <Tokens tokens={current.tokens} />}
      {current && (
        <Stack gap={6}>
          <MatchLine
            label="Buyer"
            prefix="@"
            match={current.buyer}
            onPick={(h) => pick("buyer", h)}
          />
          <MatchLine
            label="Deal"
            prefix="#"
            match={current.deal}
            onPick={(h) => pick("deal", h)}
          />
          <MatchLine
            label="Campaign"
            prefix="camp:"
            match={current.campaign}
            onPick={(h) => pick("campaign", h)}
          />
          {current.entry.type && <Text size="sm">{summary(current)}</Text>}
          {current.creates_buyer && current.buyer && (
            <Checkbox
              label={`Create a new buyer "${current.buyer.typed}"`}
              checked={createBuyer}
              onChange={(event) => setCreateBuyer(event.currentTarget.checked)}
            />
          )}
          {current.problems.map((problem) => (
            <Text key={problem} size="sm" c="red">
              {problem}
            </Text>
          ))}
        </Stack>
      )}
      {save.isError && <Alert color="red">{save.error.message}</Alert>}
      <Group justify="flex-end">
        <Text size="xs" c="dimmed">
          Logged as {broker.name}, at the current sim time
        </Text>
        {/* No loading spinner: saving takes milliseconds, so it would only flash. */}
        <Button disabled={!canSave || save.isPending} onClick={() => save.mutate()}>
          Save <Kbd ml={6} size="xs">Enter</Kbd>
        </Button>
      </Group>
    </Stack>
  );
}

/** The typed line as coloured chips; flagged ones explain themselves on hover. */
function Tokens({ tokens }: { tokens: QuickLogToken[] }) {
  return (
    <Group gap={4}>
      {tokens.map((token) => (
        <Tooltip key={token.start} label={token.problem ?? token.kind} withArrow>
          <Badge
            color={TOKEN_COLORS[token.kind]}
            variant={token.problem ? "filled" : "light"}
            tt="none"
          >
            {token.text}
          </Badge>
        </Tooltip>
      ))}
    </Group>
  );
}

function MatchLine(props: {
  label: string;
  prefix: string;
  match: QuickLogMatch | null;
  onPick: (handle: string) => void;
}) {
  const { label, prefix, match, onPick } = props;
  if (match === null) return null;
  const typed = `${prefix}${match.typed}`;
  const suggest = match.candidates.length ? " Did you mean…" : "";
  const heading = {
    found: `${label}: ${match.label} ✓`,
    ambiguous: `${label}: ${typed} could be…`,
    new: `${label}: ${typed} is new.${suggest}`,
    not_found: `${label}: no ${typed}.${suggest}`,
  }[match.status];
  return (
    <Group gap={6}>
      <Text size="sm" c={match.status === "found" ? undefined : "orange"}>
        {heading}
      </Text>
      {match.candidates.map((candidate) => (
        <Button
          key={candidate.id}
          size="compact-xs"
          variant="light"
          onClick={() => onPick(candidate.handle)}
        >
          {candidate.label}
        </Button>
      ))}
    </Group>
  );
}

/** "Message · to buyer · email · note: sent the cohort sheet" */
function summary(preview: QuickLogPreview): string {
  const { type, direction, channel, topic, amount, pass_reason, note } = preview.entry;
  const parts = [EVENT_TYPES[type ?? ""] ?? type];
  if (amount !== null) parts.push(money(amount));
  if (pass_reason) parts.push(PASS_REASONS[pass_reason] ?? pass_reason);
  if (topic) parts.push(`topic: ${topic}`);
  if (direction) parts.push(direction === "outbound" ? "to buyer" : "from buyer");
  if (channel) parts.push(channel);
  if (note) parts.push(`note: ${note}`);
  return parts.join(" · ");
}
