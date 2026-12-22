// The Deals list, built for spotting what's gone quiet: sorted by last activity (quietest
// first) by default, any column sortable, and an open deal quiet for over two weeks in orange
// with its age. Stage is quiet text with a coloured dot, since most rows say the same thing.
// Your deals or the whole firm's; the scope is in the URL (?scope=firm).

import {
  Alert,
  Anchor,
  Box,
  Group,
  SegmentedControl,
  Table,
  Text,
  Title,
  UnstyledButton,
} from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { api, type DealRow } from "./api";
import { useBroker } from "./broker";
import { useClock } from "./ClockBar";
import {
  count,
  days,
  daysBetween,
  FIGURE,
  MODELS,
  money,
  simDay,
  STAGES,
  STALE_DAYS,
} from "./format";

type Scope = "mine" | "firm";
type Key = "name" | "owner" | "stage" | "asking" | "ndas" | "offers" | "passes" | "last";
type Sort = { key: Key; up: boolean };

/** What each column sorts by. A deal with no asking price or activity sorts as the lowest. */
const VALUE: Record<Key, (d: DealRow) => string | number> = {
  name: (d) => d.name.toLowerCase(),
  owner: (d) => d.owner.name.toLowerCase(),
  stage: (d) => STAGES[d.stage]?.label ?? d.stage,
  asking: (d) => d.asking_price ?? -1,
  ndas: (d) => d.ndas,
  offers: (d) => d.offers,
  passes: (d) => d.passes,
  last: (d) => d.last_activity_at ?? "",
};

/** Closed and withdrawn deals are meant to be quiet: they're never flagged. */
const CLOSED = ["closed_won", "closed_lost", "withdrawn"];

export function DealsPage() {
  const { broker } = useBroker();
  // The scope lives in the URL (?scope=firm), so a reload or a shared link keeps it.
  const [params, setParams] = useSearchParams();
  const scope: Scope = params.get("scope") === "firm" ? "firm" : "mine";
  const deals = useQuery({
    // The broker and scope are part of the key: switching either fetches a different list.
    queryKey: ["deals", broker.id, scope],
    queryFn: () => api<DealRow[]>(`/deals?scope=${scope}`, { brokerId: broker.id }),
  });

  // Change only "scope", keeping any other setting in the URL.
  const chooseScope = (value: string) =>
    setParams((current) => {
      if (value === "firm") current.set("scope", "firm");
      else current.delete("scope");
      return current;
    });

  return (
    <Box maw={1200}>
      <Group justify="space-between" mb="xs">
        <Title order={2}>Deals</Title>
        <SegmentedControl
          transitionDuration={0} // a view switch, used often: no sliding indicator
          value={scope}
          onChange={chooseScope}
          data={[
            { value: "mine", label: "My deals" },
            { value: "firm", label: "Whole firm" },
          ]}
        />
      </Group>
      {deals.isError && (
        <Alert color="red" title="Couldn't load deals">
          {deals.error.message}
        </Alert>
      )}
      {deals.data?.length === 0 &&
        (scope === "mine" ? (
          // Their own list is empty, but colleagues may have deals: offer the way there.
          <Text c="dimmed">
            You don't own any deals yet.{" "}
            <Anchor component="button" onClick={() => chooseScope("firm")}>
              See the whole firm's deals
            </Anchor>
          </Text>
        ) : (
          <Text c="dimmed">No deals yet.</Text>
        ))}
      {deals.data && deals.data.length > 0 && (
        <DealsTable deals={deals.data} showOwner={scope === "firm"} />
      )}
    </Box>
  );
}

function DealsTable({ deals, showOwner }: { deals: DealRow[]; showOwner: boolean }) {
  const now = useClock().data?.sim_now; // dates outside the sim's year show their year
  const [sort, setSort] = useState<Sort>({ key: "last", up: true });

  const rows = [...deals].sort((a, b) => {
    const [x, y] = [VALUE[sort.key](a), VALUE[sort.key](b)];
    const order = x < y ? -1 : x > y ? 1 : 0;
    return (sort.up ? order : -order) || a.id - b.id; // ties keep a stable order
  });
  /** Days since the deal's last activity, for open deals only; null otherwise. */
  const quietDays = (d: DealRow) =>
    !CLOSED.includes(d.stage) && d.last_activity_at && now
      ? daysBetween(d.last_activity_at, now)
      : null;
  const quiet = rows.filter((d) => (quietDays(d) ?? 0) > STALE_DAYS).length;

  const header = (key: Key, label: string, right = false) => (
    <SortHeader key={key} column={key} label={label} right={right} sort={sort} onSort={setSort} />
  );

  return (
    <>
      <Text size="sm" c="dimmed" mb="sm" style={FIGURE}>
        {count(rows.length)} {rows.length === 1 ? "deal" : "deals"}
        {quiet > 0 && ` · ${count(quiet)} quiet for over two weeks`}
      </Text>
      {/* Narrower than this, the table scrolls sideways in its own box, not the whole page. */}
      <Table.ScrollContainer minWidth={820}>
        <Table highlightOnHover verticalSpacing={8}>
          <Table.Thead>
            <Table.Tr>
              {header("name", "Deal")}
              {showOwner && header("owner", "Owner")}
              {header("stage", "Stage")}
              {header("asking", "Asking", true)}
              {header("ndas", "NDAs", true)}
              {header("offers", "Offers", true)}
              {header("passes", "Passes", true)}
              {header("last", "Last activity")}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rows.map((deal) => {
              const age = quietDays(deal);
              const stale = age !== null && age > STALE_DAYS;
              const stage = STAGES[deal.stage] ?? { label: deal.stage, color: "gray" };
              return (
                <Table.Tr key={deal.id}>
                  <Table.Td>
                    {/* At most two lines; the full name is in the tooltip and on its page. */}
                    <Anchor
                      component={Link}
                      to={`/deals/${deal.slug}`}
                      c="inherit"
                      fw={500}
                      lineClamp={2}
                      title={deal.name}
                    >
                      {deal.name}
                    </Anchor>
                    <Text size="xs" c="dimmed">
                      {MODELS[deal.business_model] ?? deal.business_model}
                    </Text>
                  </Table.Td>
                  {showOwner && <Table.Td>{deal.owner.name}</Table.Td>}
                  <Table.Td>
                    <Group gap={6} wrap="nowrap">
                      <Box
                        w={8}
                        h={8}
                        bg={`${stage.color}.5`}
                        style={{ borderRadius: 4, flexShrink: 0 }}
                      />
                      <Text size="sm" style={{ whiteSpace: "nowrap" }}>
                        {stage.label}
                      </Text>
                    </Group>
                  </Table.Td>
                  <Table.Td ta="right" style={FIGURE}>
                    {money(deal.asking_price)}
                  </Table.Td>
                  <Table.Td ta="right" style={FIGURE}>
                    {count(deal.ndas)}
                  </Table.Td>
                  <Table.Td ta="right" style={FIGURE}>
                    {count(deal.offers)}
                  </Table.Td>
                  <Table.Td ta="right" style={FIGURE}>
                    {count(deal.passes)}
                  </Table.Td>
                  <Table.Td style={FIGURE}>
                    <Text size="sm" c={stale ? "orange.8" : undefined} fw={stale ? 600 : undefined}>
                      {deal.last_activity_at ? simDay(deal.last_activity_at, now) : "–"}
                    </Text>
                    {stale && (
                      <Text size="xs" c="orange.8">
                        quiet {days(age)}
                      </Text>
                    )}
                  </Table.Td>
                </Table.Tr>
              );
            })}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </>
  );
}

/**
 * A column heading that sorts by it. Clicking the current column flips the order; a new column
 * starts A-Z for text, oldest first for last activity (quietest on top), biggest first for
 * numbers. The arrow keeps its space when hidden, so headings don't shift.
 */
function SortHeader(props: {
  column: Key;
  label: string;
  right: boolean;
  sort: Sort;
  onSort: (sort: Sort) => void;
}) {
  const { column, label, right, sort } = props;
  const active = sort.key === column;
  const firstUp = ["name", "owner", "stage", "last"].includes(column);
  return (
    <Table.Th
      ta={right ? "right" : undefined}
      aria-sort={active ? (sort.up ? "ascending" : "descending") : undefined}
    >
      <UnstyledButton
        fz="sm"
        fw={600}
        w="100%"
        ta={right ? "right" : "left"}
        style={{ whiteSpace: "nowrap" }}
        onClick={() => props.onSort({ key: column, up: active ? !sort.up : firstUp })}
      >
        {label}
        <Text span c={active ? undefined : "transparent"} ml={4} fz="xs" aria-hidden>
          {sort.up ? "▲" : "▼"}
        </Text>
      </UnstyledButton>
    </Table.Th>
  );
}
