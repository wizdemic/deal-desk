// One deal's page: numbers, recent activity, checklist, listing copy and stage history.

import {
  Alert,
  Anchor,
  Badge,
  Card,
  Grid,
  Group,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Title,
} from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import { Link, useParams } from "react-router";

import { ApiError, api, type Deal, type DealEvent } from "./api";
import { useClock } from "./ClockBar";
import { StageBadge } from "./DealsPage";
import {
  CHECKLIST_STATUSES,
  EVENT_TYPES,
  MODELS,
  PASS_REASONS,
  STAGES,
  money,
  simDate,
  simDay,
  simDayTime,
} from "./format";

// The tracker brings the chart library (about 140 KB gzipped): load it only on deal pages.
const Tracker = lazy(() => import("./Tracker").then((module) => ({ default: module.Tracker })));

export function DealPage() {
  const { slug = "" } = useParams();
  const deal = useQuery({ queryKey: ["deal", slug], queryFn: () => api<Deal>(`/deals/${slug}`) });

  return (
    <Stack>
      <Anchor component={Link} to="/deals" size="sm">
        ← Deals
      </Anchor>
      {deal.isError && (
        <Alert color="red" title={isNotFound(deal.error) ? "No such deal" : "Couldn't load deal"}>
          {deal.error.message}
        </Alert>
      )}
      {deal.data && <DealDetail deal={deal.data} />}
    </Stack>
  );
}

function isNotFound(error: Error): boolean {
  return error instanceof ApiError && error.status === 404;
}

function DealDetail({ deal }: { deal: Deal }) {
  const now = useClock().data?.sim_now; // dates outside the sim's year show their year
  return (
    <>
      <div>
        <Group gap="sm">
          <Title order={2}>{deal.name}</Title>
          <StageBadge stage={deal.stage} />
        </Group>
        <Text c="dimmed">
          {[deal.niche, MODELS[deal.business_model], `owned by ${deal.owner.name}`]
            .filter(Boolean)
            .join(" · ")}
        </Text>
      </div>
      <Numbers deal={deal} />
      <Grid>
        <Grid.Col span={{ base: 12, lg: 8 }}>
          <Card withBorder>
            <RecentActivity events={deal.recent_events} now={now} />
          </Card>
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 4 }}>
          <Stack>
            <Card withBorder>
              <Checklist checklist={deal.checklist} now={now} />
            </Card>
            <Card withBorder>
              <ListingCopies copies={deal.listing_copies} />
            </Card>
            {deal.stage_history.length > 0 && (
              <Card withBorder>
                <StageHistory changes={deal.stage_history} now={now} />
              </Card>
            )}
          </Stack>
        </Grid.Col>
      </Grid>
      <Suspense>
        <Tracker slug={deal.slug} />
      </Suspense>
    </>
  );
}

function Numbers({ deal }: { deal: Deal }) {
  const { asking_price: asking, ttm_profit: profit } = deal;
  const multiple = asking && profit ? `${(asking / profit).toFixed(1)}×` : "–";
  const figures = [
    ["Asking price", money(deal.asking_price)],
    ["TTM revenue", money(deal.ttm_revenue)],
    ["TTM profit", money(deal.ttm_profit)],
    ["Profit multiple", multiple],
  ];
  return (
    <SimpleGrid cols={{ base: 2, sm: 4 }}>
      {figures.map(([label, value]) => (
        <Card key={label} withBorder padding="sm">
          <Text size="xs" c="dimmed">
            {label}
          </Text>
          <Text fw={600} size="lg">
            {value}
          </Text>
        </Card>
      ))}
    </SimpleGrid>
  );
}

function RecentActivity({ events, now }: { events: DealEvent[]; now?: string }) {
  return (
    <>
      <Title order={4} mb="sm">
        Recent activity
      </Title>
      {events.length === 0 ? (
        <Text c="dimmed">Nothing yet.</Text>
      ) : (
        <Table verticalSpacing={6}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>When</Table.Th>
              <Table.Th>What</Table.Th>
              <Table.Th>Buyer</Table.Th>
              <Table.Th>Note</Table.Th>
              <Table.Th>Logged by</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {events.map((event) => (
              <Table.Tr key={event.id}>
                <Table.Td style={{ whiteSpace: "nowrap" }}>
                  <Text size="sm">{simDayTime(event.occurred_at, now)}</Text>
                  <Group gap={4}>
                    <Text size="xs" c="dimmed">
                      {event.week <= 0 ? "before week 1" : `week ${event.week}`}
                    </Text>
                    {event.late && (
                      <Badge
                        size="xs"
                        color="orange"
                        variant="light"
                        title="Arrived after its week ended"
                      >
                        late
                      </Badge>
                    )}
                  </Group>
                </Table.Td>
                <Table.Td>
                  <Text size="sm">{describe(event)}</Text>
                  <Text size="xs" c="dimmed">
                    {via(event)}
                  </Text>
                </Table.Td>
                <Table.Td>{event.buyer?.name ?? "–"}</Table.Td>
                <Table.Td>
                  <Text size="sm" lineClamp={2}>
                    {event.note ?? ""}
                  </Text>
                </Table.Td>
                <Table.Td>{event.logged_by.name}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
    </>
  );
}

/** "Pass: valuation", "Offer: $230,000 (LOI)", "Diligence question: churn" */
function describe(event: DealEvent): string {
  const label = EVENT_TYPES[event.type] ?? event.type;
  const { amount, loi, topic } = event.details;
  if (event.pass_reason) return `${label}: ${PASS_REASONS[event.pass_reason] ?? event.pass_reason}`;
  if (typeof amount === "number") return `${label}: ${money(amount)}${loi ? " (LOI)" : ""}`;
  if (typeof topic === "string") return `${label}: ${topic}`;
  return label;
}

const DIRECTIONS = { inbound: "from buyer", outbound: "to buyer" };

/** "from buyer · platform", "to buyer · phone"; empty for events with neither */
function via(event: DealEvent): string {
  const who = event.direction === null ? null : DIRECTIONS[event.direction];
  return [who, event.channel].filter(Boolean).join(" · ");
}

function Checklist({ checklist, now }: { checklist: Deal["checklist"]; now?: string }) {
  return (
    <>
      <Title order={4}>Checklist</Title>
      <Text size="sm" c="dimmed" mb="sm">
        {checklist.received}/{checklist.total} received, {checklist.verified} verified
      </Text>
      <Stack gap={6}>
        {checklist.items.map((item) => {
          const status = CHECKLIST_STATUSES[item.status];
          const since = item.verified_at ?? item.received_at ?? item.requested_at;
          return (
            <Group key={item.key} justify="space-between" wrap="nowrap" gap="xs">
              <Text size="sm">{item.label}</Text>
              <Badge
                color={status.color}
                variant="light"
                title={since ? `since ${simDay(since, now)}` : undefined}
              >
                {status.label}
              </Badge>
            </Group>
          );
        })}
      </Stack>
    </>
  );
}

function ListingCopies({ copies }: { copies: Deal["listing_copies"] }) {
  return (
    <>
      <Title order={4} mb="sm">
        Listing copy
      </Title>
      <Stack gap="sm">
        {[...copies].reverse().map((copy) => (
          <div key={copy.name}>
            <Group gap="xs">
              <Text size="sm" fw={600}>
                {copy.name}
              </Text>
              {copy.ended_at === null && (
                <Badge size="xs" color="green" variant="light">
                  live
                </Badge>
              )}
            </Group>
            <Text size="sm">“{copy.headline ?? "no headline"}”</Text>
            <Text size="xs" c="dimmed">
              {simDate(copy.started_at)}
              {copy.ended_at ? ` – ${simDate(copy.ended_at)}` : " – now"}
            </Text>
          </div>
        ))}
      </Stack>
    </>
  );
}

function StageHistory({ changes, now }: { changes: Deal["stage_history"]; now?: string }) {
  const label = (stage: string | null) => (stage ? (STAGES[stage]?.label ?? stage) : "–");
  return (
    <>
      <Title order={4} mb="sm">
        Stage history
      </Title>
      <Stack gap={4}>
        {changes.map((change, i) => (
          <Text key={i} size="sm">
            {simDay(change.at, now)}: {label(change.from_stage)} → {label(change.to_stage)}{" "}
            <Text span size="xs" c="dimmed">
              by {change.by.name}
            </Text>
          </Text>
        ))}
      </Stack>
    </>
  );
}
