// The seller side of a deal page: the due-diligence checklist and blockers (SPEC F0.8, step 6a).
// Overdue requests and blockers open more than 5 days are what rule R3 will chase (step 6b).
// A requested item or a blocker can name the buyers waiting on it; the round-up shows them.
// On a closed or withdrawn deal (`closed`) both are read-only: there's nothing left to chase.

import {
  Anchor,
  Badge,
  Box,
  Button,
  Group,
  Menu,
  MultiSelect,
  Popover,
  Select,
  Stack,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  api,
  type Blocker,
  type BlockerKind,
  type BuyerOption,
  type ChecklistItem,
  type ChecklistStatus,
  type Deal,
} from "./api";
import { useBroker } from "./broker";
import { BLOCKER_KINDS, CHECKLIST_STATUSES, days, daysBetween, FIGURE, simDay } from "./format";

/** Re-fetch the deal page after a change here. */
function useRefreshDeal(slug: string) {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: ["deal", slug] });
}

// --- checklist ----------------------------------------------------------------------------------

export function Checklist(props: {
  slug: string;
  checklist: Deal["checklist"];
  now?: string;
  closed?: boolean;
}) {
  const { slug, checklist, now, closed = false } = props;
  return (
    <>
      <Title order={4}>Checklist</Title>
      <Text size="xs" c="dimmed" mb="xs" style={FIGURE}>
        {checklist.received} of {checklist.total} received · {checklist.verified} verified
      </Text>
      <Stack gap={6}>
        {checklist.items.map((item) => (
          <Group key={item.key} justify="space-between" wrap="nowrap" gap="xs" align="flex-start">
            <Box style={{ minWidth: 0 }}>
              <Text size="sm">{item.label}</Text>
              {item.status === "requested" && (
                <Group gap={6}>
                  {item.wanted_by.length > 0 && (
                    <Text size="xs" c="dimmed">
                      for {names(item.wanted_by)}
                    </Text>
                  )}
                  {!closed && <AddBuyers slug={slug} item={item} />}
                </Group>
              )}
            </Box>
            {closed ? (
              <Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>
                {CHECKLIST_STATUSES[item.status].label}
              </Text>
            ) : (
              <StatusMenu slug={slug} item={item} now={now} />
            )}
          </Group>
        ))}
      </Stack>
    </>
  );
}

/** "+ buyer": record more buyers waiting on a requested item. */
function AddBuyers({ slug, item }: { slug: string; item: ChecklistItem }) {
  const { broker } = useBroker();
  const refresh = useRefreshDeal(slug);
  const [opened, setOpened] = useState(false);
  const [chosen, setChosen] = useState<string[]>([]);
  const add = useMutation({
    mutationFn: () =>
      api<ChecklistItem>(`/deals/${slug}/checklist/${item.key}/buyers`, {
        method: "POST",
        body: { buyer_ids: chosen.map(Number) },
        brokerId: broker.id,
      }),
    onSuccess: async () => {
      await refresh();
      setChosen([]);
      setOpened(false);
    },
  });

  return (
    <Popover
      opened={opened}
      onChange={setOpened}
      position="bottom-start"
      trapFocus
      withinPortal
    >
      <Popover.Target>
        <Anchor component="button" size="xs" onClick={() => setOpened((o) => !o)}>
          + buyer
        </Anchor>
      </Popover.Target>
      <Popover.Dropdown>
        <Stack gap={6} w={260}>
          <BuyerPicker
            label="Buyers waiting on it"
            value={chosen}
            onChange={setChosen}
            exclude={item.wanted_by.map((b) => b.id)}
            inPopover
          />
          {add.isError && (
            <Text size="xs" c="red">
              {add.error.message}
            </Text>
          )}
          <Button
            size="xs"
            disabled={chosen.length === 0 || add.isPending}
            onClick={() => add.mutate()}
          >
            Add
          </Button>
        </Stack>
      </Popover.Dropdown>
    </Popover>
  );
}

/** Pick buyers by name; the firm's buyers list is fetched once and shared. */
function BuyerPicker(props: {
  label: string;
  value: string[];
  onChange: (ids: string[]) => void;
  exclude?: number[]; // already recorded
  inPopover?: boolean; // keep the options inside the popover, so picking doesn't close it
}) {
  const buyers = useQuery({ queryKey: ["buyers"], queryFn: () => api<BuyerOption[]>("/buyers") });
  const skip = new Set(props.exclude ?? []);
  return (
    <MultiSelect
      size="xs"
      label={props.label}
      placeholder={buyers.isPending ? "Loading buyers…" : "Search buyers"}
      data={(buyers.data ?? [])
        .filter((b) => !skip.has(b.id))
        .map((b) => ({
          value: String(b.id),
          label: b.company ? `${b.name} (${b.company})` : b.name,
        }))}
      value={props.value}
      onChange={props.onChange}
      searchable
      hidePickedOptions
      nothingFoundMessage="No buyer by that name"
      comboboxProps={{ withinPortal: !props.inPopover }}
      error={buyers.isError ? buyers.error.message : undefined}
    />
  );
}

function names(people: { name: string }[]): string {
  return people.map((p) => p.name).join(", ");
}

/**
 * The item's status as a small button with a chevron, so it looks clickable: quiet grey while
 * nothing's asked, coloured after. It offers every status (back too, to fix mistakes).
 */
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
  const quiet = item.status === "not_requested";

  return (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target>
        <Button
          size="compact-xs"
          variant={quiet ? "default" : "light"}
          color={quiet ? "gray" : current.color}
          rightSection="▾"
          disabled={change.isPending}
          aria-label={`${item.label}: ${current.label}. Change status`}
          title={since ? `since ${simDay(since, now)}` : undefined}
          style={{ flexShrink: 0 }}
        >
          {current.label}
        </Button>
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

export function Blockers(props: {
  slug: string;
  blockers: Blocker[];
  now?: string;
  closed?: boolean;
}) {
  const { slug, blockers, now, closed = false } = props;
  const [adding, setAdding] = useState(false);
  const [showResolved, setShowResolved] = useState(false);
  const open = blockers.filter((b) => b.resolved_at === null);
  const resolved = blockers.filter((b) => b.resolved_at !== null);

  return (
    <>
      <Group justify="space-between" mb="sm">
        <Title order={4}>Seller blockers</Title>
        {!adding && !closed && (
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
          <OpenBlocker key={b.id} slug={slug} blocker={b} now={now} closed={closed} />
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

function OpenBlocker(props: { slug: string; blocker: Blocker; now?: string; closed: boolean }) {
  const { slug, blocker, now, closed } = props;
  const refresh = useRefreshDeal(slug);
  const resolve = useMutation({
    mutationFn: () => api<Blocker>(`/blockers/${blocker.id}/resolve`, { method: "PUT" }),
    onSuccess: refresh,
  });
  // Whole sim days since it was opened; only known once the clock has loaded.
  const open = now ? daysBetween(blocker.opened_at, now) : null;

  return (
    <Group justify="space-between" wrap="nowrap" gap="xs" align="flex-start">
      <div>
        <Group gap={6}>
          <Badge size="xs" color="orange" variant="light">
            {BLOCKER_KINDS[blocker.kind]}
          </Badge>
          {open !== null && (
            <Text size="xs" c={open > 5 ? "red" : "dimmed"} style={FIGURE}>
              open {days(open)}
            </Text>
          )}
        </Group>
        <Text size="sm">{blocker.description}</Text>
        {blocker.wanted_by.length > 0 && (
          <Text size="xs" c="dimmed">
            for {names(blocker.wanted_by)}
          </Text>
        )}
        <Text size="xs" c="dimmed">
          logged by {blocker.logged_by.name}, {simDay(blocker.opened_at, now)}
        </Text>
        {resolve.isError && (
          <Text size="xs" c="red">
            {resolve.error.message}
          </Text>
        )}
      </div>
      {!closed && (
        <Button
          size="compact-xs"
          variant="subtle"
          disabled={resolve.isPending}
          onClick={() => resolve.mutate()}
        >
          Resolve
        </Button>
      )}
    </Group>
  );
}

function BlockerForm({ slug, onDone }: { slug: string; onDone: () => void }) {
  const { broker } = useBroker();
  const refresh = useRefreshDeal(slug);
  const [kind, setKind] = useState<BlockerKind>("other");
  const [description, setDescription] = useState("");
  const [waiting, setWaiting] = useState<string[]>([]);
  const log = useMutation({
    mutationFn: () =>
      api<Blocker>(`/deals/${slug}/blockers`, {
        method: "POST",
        body: { kind, description: description.trim(), for_buyer_ids: waiting.map(Number) },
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
      <BuyerPicker label="Buyers waiting on it (optional)" value={waiting} onChange={setWaiting} />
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
