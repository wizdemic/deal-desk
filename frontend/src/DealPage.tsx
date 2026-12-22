// One deal's page, answering "what do I do here?" first. A closed or withdrawn deal says so in
// a banner and stops offering work. The figures are one line, not four cards. The main column
// starts with this deal's open steps, then recent activity grouped by week (the latest eight,
// "logged by" only when someone other than the owner logged it). The side column holds the
// seller's side: checklist and blockers. Stage history is folded away; listing copy versions
// are in the tracker below.

import {
  Alert,
  Anchor,
  Box,
  Button,
  Card,
  Grid,
  Group,
  Stack,
  Table,
  Text,
  Title,
} from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { Fragment, lazy, Suspense, useState } from "react";
import { Link, useParams } from "react-router";

import { ApiError, api, type Channel, type Deal, type DealEvent } from "./api";
import { useClock } from "./ClockBar";
import {
  CHANNELS,
  EVENT_TYPES,
  FIGURE,
  MODELS,
  money,
  PASS_REASONS,
  simDay,
  simDayTime,
  STAGES,
} from "./format";
import { ImportChat } from "./ImportChat";
import { Blockers, Checklist } from "./SellerSide";
import { StepRow } from "./StepRow";
import { useMyStepList } from "./Steps";

// The tracker brings the chart library (about 140 KB gzipped): load it only on deal pages.
const Tracker = lazy(() => import("./Tracker").then((module) => ({ default: module.Tracker })));

const CLOSED = ["closed_won", "closed_lost", "withdrawn"]; // nothing left to do on these
const RECENT = 8; // activity rows shown before "Show all"
const DIRECTIONS: Record<string, string> = { inbound: "from buyer", outbound: "to buyer" };

export function DealPage() {
  const { slug = "" } = useParams();
  const deal = useQuery({ queryKey: ["deal", slug], queryFn: () => api<Deal>(`/deals/${slug}`) });

  return (
    <Stack maw={1200}>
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
  const steps = useMyStepList();
  const closed = CLOSED.includes(deal.stage);
  const stage = STAGES[deal.stage] ?? { label: deal.stage, color: "gray" };
  const lastChange = deal.stage_history.at(-1);
  const open = (steps.data ?? []).filter(
    (s) => s.deal.slug === deal.slug && (s.status === "proposed" || s.status === "accepted"),
  );
  const { asking_price: asking, ttm_revenue: revenue, ttm_profit: profit } = deal;

  return (
    <>
      <div>
        <Group justify="space-between" align="flex-start" wrap="nowrap">
          <Group gap="sm" align="baseline">
            <Title order={2}>{deal.name}</Title>
            <Text c={`${stage.color}.8`} fw={500}>
              {stage.label}
            </Text>
          </Group>
          {!closed && <ImportChat deal={deal} />}
        </Group>
        <Text size="sm" c="dimmed">
          {[deal.niche, MODELS[deal.business_model], `owned by ${deal.owner.name}`]
            .filter(Boolean)
            .join(" · ")}
        </Text>
        <Text size="sm" mt={6} style={{ fontVariantNumeric: "tabular-nums" }}>
          <b>{money(asking)}</b> asking · {money(revenue)} revenue · {money(profit)} profit (TTM)
          {asking && profit ? ` · ${(asking / profit).toFixed(1)}× profit` : ""}
        </Text>
      </div>

      {closed && lastChange && (
        <Alert
          color="gray"
          variant="light"
          title={`${stage.label} on ${simDay(lastChange.at, now)}`}
        >
          {lastChange.by.name} moved it from{" "}
          {STAGES[lastChange.from_stage ?? ""]?.label ?? "–"}. Nothing here needs action any
          more; the history stays for reference.
        </Alert>
      )}

      <Grid>
        <Grid.Col span={{ base: 12, lg: 8 }}>
          <Stack gap="lg">
            {!closed && (
              // Only the acting broker's steps: on a colleague's deal this is usually empty.
              <section>
                <Title order={4} mb={4}>
                  Your open steps{" "}
                  <Text span c="dimmed" fw={400} style={FIGURE}>
                    {open.length}
                  </Text>
                </Title>
                {open.length === 0 ? (
                  <Text size="sm" c="dimmed">
                    Nothing for you to do on this deal right now.
                  </Text>
                ) : (
                  now &&
                  open.map((s) => <StepRow key={s.id} step={s} now={now} showDeal={false} />)
                )}
              </section>
            )}
            <Activity events={deal.recent_events} ownerId={deal.owner.id} now={now} />
          </Stack>
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 4 }}>
          <Stack>
            <Card withBorder>
              <Checklist slug={deal.slug} checklist={deal.checklist} now={now} closed={closed} />
            </Card>
            <Card withBorder>
              <Blockers slug={deal.slug} blockers={deal.blockers} now={now} closed={closed} />
            </Card>
            {deal.stage_history.length > 0 && (
              <StageHistory changes={deal.stage_history} now={now} />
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

/** Recent events, newest first, with a heading row each time the week changes. */
function Activity(props: { events: DealEvent[]; ownerId: number; now?: string }) {
  const [all, setAll] = useState(false);
  const shown = all ? props.events : props.events.slice(0, RECENT);
  return (
    <section>
      <Title order={4} mb={4}>
        Recent activity
      </Title>
      {shown.length === 0 ? (
        <Text size="sm" c="dimmed">
          Nothing yet.
        </Text>
      ) : (
        <Table verticalSpacing={6} fz="sm">
          <Table.Tbody>
            {shown.map((event, i) => (
              <Fragment key={event.id}>
                {(i === 0 || shown[i - 1].week !== event.week) && (
                  <Table.Tr>
                    <Table.Td colSpan={4} pt="sm">
                      <Text size="xs" c="dimmed" fw={600} tt="uppercase">
                        {event.week <= 0 ? "Before week 1" : `Week ${event.week}`}
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                )}
                <Table.Tr>
                  <Table.Td w={120} style={FIGURE} c="dimmed">
                    {simDayTime(event.occurred_at, props.now)}
                  </Table.Td>
                  <Table.Td w={150} style={{ whiteSpace: "nowrap" }}>
                    {event.buyer?.name ?? "–"}
                  </Table.Td>
                  <Table.Td w={190}>
                    {describe(event)}
                    <Text size="xs" c="dimmed">
                      {via(event)}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm" lineClamp={2}>
                      {event.note ?? ""}
                    </Text>
                    {event.logged_by.id !== props.ownerId && (
                      <Text size="xs" c="dimmed">
                        logged by {event.logged_by.name}
                      </Text>
                    )}
                  </Table.Td>
                </Table.Tr>
              </Fragment>
            ))}
          </Table.Tbody>
        </Table>
      )}
      {props.events.length > RECENT && (
        <Button variant="subtle" size="compact-sm" mt={4} onClick={() => setAll(!all)}>
          {all ? "Show the latest only" : `Show all ${props.events.length}`}
        </Button>
      )}
    </section>
  );
}

/** "Pass: valuation", "Offer: $230,000 (LOI)", "Question: churn" */
function describe(event: DealEvent): string {
  const label =
    event.type === "diligence_question" ? "Question" : (EVENT_TYPES[event.type] ?? event.type);
  const { amount, loi, topic } = event.details;
  if (event.pass_reason) return `${label}: ${PASS_REASONS[event.pass_reason] ?? event.pass_reason}`;
  if (typeof amount === "number") return `${label}: ${money(amount)}${loi ? " (LOI)" : ""}`;
  if (typeof topic === "string") return `${label}: ${topic}`;
  return label;
}

/** "from buyer · Platform", "to buyer · Phone · arrived late"; empty when none apply */
function via(event: DealEvent): string {
  return [
    event.direction && DIRECTIONS[event.direction],
    event.channel && (CHANNELS[event.channel as Channel] ?? event.channel),
    event.late && "arrived late",
  ]
    .filter(Boolean)
    .join(" · ");
}

/** Folded by default: it's for reference, rarely needed. */
function StageHistory({ changes, now }: { changes: Deal["stage_history"]; now?: string }) {
  const [open, setOpen] = useState(false);
  const label = (stage: string | null) => (stage ? (STAGES[stage]?.label ?? stage) : "–");
  return (
    <Box px="xs">
      <Anchor
        component="button"
        type="button"
        size="sm"
        c="dimmed"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {open ? "▾" : "▸"} Stage history ({changes.length})
      </Anchor>
      {open &&
        changes.map((change, i) => (
          <Text key={i} size="sm" mt={4}>
            {simDay(change.at, now)}: {label(change.from_stage)} → {label(change.to_stage)}{" "}
            <Text span size="xs" c="dimmed">
              by {change.by.name}
            </Text>
          </Text>
        ))}
    </Box>
  );
}
