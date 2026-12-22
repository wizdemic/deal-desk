// The seller side of a deal page: the due-diligence checklist and blockers (SPEC F0.8, step 6a).
// Overdue requests and blockers open more than 5 days are what rule R3 will chase (step 6b).

import {
  Anchor,
  Badge,
  Button,
  Group,
  Menu,
  Select,
  Stack,
  Text,
  TextInput,
  Title,
  UnstyledButton,
} from "@mantine/core";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  api,
  type Blocker,
  type BlockerKind,
  type ChecklistItem,
  type ChecklistStatus,
  type Deal,
} from "./api";
import { useBroker } from "./broker";
import { BLOCKER_KINDS, CHECKLIST_STATUSES, simDay } from "./format";

const DAY = 24 * 3600 * 1000;

/** Re-fetch the deal page after a change here. */
function useRefreshDeal(slug: string) {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: ["deal", slug] });
}

// --- checklist ----------------------------------------------------------------------------------

export function Checklist(props: { slug: string; checklist: Deal["checklist"]; now?: string }) {
  const { slug, checklist, now } = props;
  return (
    <>
      <Title order={4}>Checklist</Title>
      <Text size="sm" c="dimmed" mb="sm">
        {checklist.received}/{checklist.total} received, {checklist.verified} verified
      </Text>
      <Stack gap={6}>
        {checklist.items.map((item) => (
          <Group key={item.key} justify="space-between" wrap="nowrap" gap="xs">
            <Text size="sm">{item.label}</Text>
            <StatusMenu slug={slug} item={item} now={now} />
          </Group>
        ))}
      </Stack>
    </>
  );
}

/** The item's status badge; clicking it offers every status (back too, to fix mistakes). */
function StatusMenu({ slug, item, now }: { slug: string; item: ChecklistItem; now?: string }) {
  const refresh = useRefreshDeal(slug);
  const change = useMutation({
    mutationFn: (status: ChecklistStatus) =>
      api<ChecklistItem>(`/deals/${slug}/checklist/${item.key}`, {
        method: "PUT",
        body: { status },
      }),
    onSuccess: refresh,
  });
  const current = CHECKLIST_STATUSES[item.status];
  const since = item.verified_at ?? item.received_at ?? item.requested_at;

  return (
    <Menu position="bottom-end" transitionProps={{ duration: 0 }} withinPortal>
      <Menu.Target>
        <UnstyledButton
          disabled={change.isPending}
          aria-label={`${item.label}: ${current.label}. Change status`}
          title={since ? `since ${simDay(since, now)}` : undefined}
        >
          <Badge color={current.color} variant="light" style={{ cursor: "pointer" }}>
            {current.label} ▾
          </Badge>
        </UnstyledButton>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>Mark as</Menu.Label>
        {(Object.keys(CHECKLIST_STATUSES) as ChecklistStatus[]).map((status) => (
          <Menu.Item
            key={status}
            disabled={status === item.status}
            onClick={() => change.mutate(status)}
          >
            {CHECKLIST_STATUSES[status].label}
          </Menu.Item>
        ))}
        {change.isError && (
          <Text size="xs" c="red" px="sm" py={4}>
            {change.error.message}
          </Text>
        )}
      </Menu.Dropdown>
    </Menu>
  );
}

// --- blockers -----------------------------------------------------------------------------------

export function Blockers(props: { slug: string; blockers: Blocker[]; now?: string }) {
  const { slug, blockers, now } = props;
  const [adding, setAdding] = useState(false);
  const [showResolved, setShowResolved] = useState(false);
  const open = blockers.filter((b) => b.resolved_at === null);
  const resolved = blockers.filter((b) => b.resolved_at !== null);

  return (
    <>
      <Group justify="space-between" mb="sm">
        <Title order={4}>Seller blockers</Title>
        {!adding && (
          <Button size="compact-xs" variant="light" onClick={() => setAdding(true)}>
            Log blocker
          </Button>
        )}
      </Group>
      {adding && <BlockerForm slug={slug} onDone={() => setAdding(false)} />}
      {open.length === 0 && !adding && (
        <Text size="sm" c="dimmed">
          Nothing blocking from the seller's side.
        </Text>
      )}
      <Stack gap="xs">
        {open.map((b) => (
          <OpenBlocker key={b.id} slug={slug} blocker={b} now={now} />
        ))}
      </Stack>
      {resolved.length > 0 && (
        <>
          <Anchor
            component="button"
            size="xs"
            mt="sm"
            onClick={() => setShowResolved(!showResolved)}
          >
            {showResolved ? "Hide" : "Show"} {resolved.length} resolved
          </Anchor>
          {showResolved &&
            // `resolved` holds only blockers with a resolved_at, hence the `!` below.
            resolved.map((b) => (
              <Text key={b.id} size="xs" c="dimmed" mt={4}>
                {BLOCKER_KINDS[b.kind]}: {b.description} (resolved {simDay(b.resolved_at!, now)})
              </Text>
            ))}
        </>
      )}
    </>
  );
}

function OpenBlocker({ slug, blocker, now }: { slug: string; blocker: Blocker; now?: string }) {
  const refresh = useRefreshDeal(slug);
  const resolve = useMutation({
    mutationFn: () => api<Blocker>(`/blockers/${blocker.id}/resolve`, { method: "PUT" }),
    onSuccess: refresh,
  });
  // Whole sim days since it was opened; only known once the clock has loaded.
  const days = now ? Math.floor((Date.parse(now) - Date.parse(blocker.opened_at)) / DAY) : null;

  return (
    <Group justify="space-between" wrap="nowrap" gap="xs" align="flex-start">
      <div>
        <Group gap={6}>
          <Badge size="xs" color="orange" variant="light">
            {BLOCKER_KINDS[blocker.kind]}
          </Badge>
          {days !== null && (
            <Text size="xs" c={days > 5 ? "red" : "dimmed"}>
              open {days === 1 ? "1 day" : `${days} days`}
            </Text>
          )}
        </Group>
        <Text size="sm">{blocker.description}</Text>
        <Text size="xs" c="dimmed">
          logged by {blocker.logged_by.name}, {simDay(blocker.opened_at, now)}
        </Text>
        {resolve.isError && (
          <Text size="xs" c="red">
            {resolve.error.message}
          </Text>
        )}
      </div>
      <Button
        size="compact-xs"
        variant="subtle"
        disabled={resolve.isPending}
        onClick={() => resolve.mutate()}
      >
        Resolve
      </Button>
    </Group>
  );
}

function BlockerForm({ slug, onDone }: { slug: string; onDone: () => void }) {
  const { broker } = useBroker();
  const refresh = useRefreshDeal(slug);
  const [kind, setKind] = useState<BlockerKind>("other");
  const [description, setDescription] = useState("");
  const log = useMutation({
    mutationFn: () =>
      api<Blocker>(`/deals/${slug}/blockers`, {
        method: "POST",
        body: { kind, description: description.trim() },
        brokerId: broker.id,
      }),
    onSuccess: async () => {
      await refresh();
      onDone();
    },
  });

  return (
    <Stack gap={6} mb="sm" p="sm" bg="gray.0" style={{ borderRadius: "var(--mantine-radius-sm)" }}>
      <Select
        size="xs"
        label="Kind"
        data={(Object.keys(BLOCKER_KINDS) as BlockerKind[]).map((value) => ({
          value,
          label: BLOCKER_KINDS[value],
        }))}
        value={kind}
        onChange={(value) => value && setKind(value as BlockerKind)}
        allowDeselect={false}
      />
      <TextInput
        size="xs"
        label="What's blocking"
        placeholder="No 2024 P&L yet"
        value={description}
        onChange={(event) => setDescription(event.currentTarget.value)}
        maxLength={2000}
      />
      {log.isError && (
        <Text size="xs" c="red">
          {log.error.message}
        </Text>
      )}
      <Group gap="xs">
        <Button
          size="xs"
          disabled={!description.trim() || log.isPending}
          onClick={() => log.mutate()}
        >
          Log blocker
        </Button>
        <Button size="xs" variant="subtle" onClick={onDone}>
          Cancel
        </Button>
      </Group>
    </Stack>
  );
}
