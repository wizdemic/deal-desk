// The weekly round-up (SPEC F2): "On Monday, I want to know in 5 minutes where each of my
// deals stands." One frozen digest per week, read as a review, not a second to-do list: each
// thing appears once, as one line, with no step buttons. Acting happens on Today.
//
// The digest's text and numbers are as they were when the week ended. Two things are live:
// a line whose step has been dealt with since is greyed ("handled since"), and the pulse,
// asked on the five most urgent deals while the week is open (SPEC S1).

import {
  Alert,
  Anchor,
  Box,
  Button,
  Card,
  Group,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Title,
} from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router";

import {
  api,
  type DealCard as Card_,
  type Digest,
  type DigestPayload,
  type DigestRow,
} from "./api";
import { useBroker } from "./broker";
import { count, days, FIGURE, PASS_REASONS, simDate, STAGES } from "./format";
import { useMySteps } from "./Steps";

const PULSE_DEALS = 5; // ask about the most urgent few, not every deal every week

export function DigestPage() {
  const { broker } = useBroker();
  const { week } = useParams();
  const weeks = useQuery({
    queryKey: ["digests", broker.id],
    queryFn: () => api<DigestRow[]>("/digests", { brokerId: broker.id }),
  });

  if (!weeks.data) return null; // no spinner: it answers in milliseconds
  if (weeks.data.length === 0) {
    return (
      <Stack gap="xs" maw={960}>
        <Title order={2}>Weekly round-up</Title>
        <Text c="dimmed">
          The first round-up is made when week 1 ends. Until then, everything to do is on{" "}
          <Anchor component={Link} to="/">
            Today
          </Anchor>
          .
        </Text>
      </Stack>
    );
  }
  if (week === undefined) return <Navigate to={`/digest/${weeks.data[0].week}`} replace />;
  return <Week week={Number(week)} weeks={weeks.data} />;
}

function Week({ week, weeks }: { week: number; weeks: DigestRow[] }) {
  const { broker } = useBroker();
  const navigate = useNavigate();
  const steps = useMySteps();
  const digest = useQuery({
    queryKey: ["digest", broker.id, week],
    queryFn: () => api<Digest>(`/digests/${week}`, { brokerId: broker.id }),
  });

  const header = (
    <Group justify="space-between" align="flex-end">
      <div>
        <Title order={2}>Weekly round-up</Title>
        {digest.data && (
          <Text size="sm" c="dimmed">
            Week {week}, made {simDate(digest.data.created_at)}
          </Text>
        )}
      </div>
      <Select
        aria-label="Week"
        w={130}
        allowDeselect={false}
        value={String(week)}
        data={weeks.map((w) => ({ value: String(w.week), label: `Week ${w.week}` }))}
        onChange={(value) => value && navigate(`/digest/${value}`)}
      />
    </Group>
  );
  if (digest.isError) {
    return (
      <Stack maw={960}>
        {header}
        <Text c="red">{digest.error.message}</Text>
      </Stack>
    );
  }
  if (!digest.data) return header;

  const { payload, late_events: late } = digest.data;
  /** Whether a frozen line's step is still open now: not done, dismissed or resolved. */
  const stillOpen = (id: number | null) => id !== null && steps.data?.has(id) === true;
  /** Whether it's on Today now: open, and not snoozed. */
  const onToday = (id: number) => {
    const status = steps.data?.get(id)?.status;
    return status === "proposed" || status === "accepted";
  };
  // One line per overdue thing (checklist item or blocker), not one paragraph per deal.
  const sellerLines = payload.seller.flatMap((s) =>
    [
      ...s.items.map((i) => ({ what: i.label, days: i.days, buyers: i.buyers })),
      ...s.blockers.map((b) => ({ what: b.description, days: b.days, buyers: b.buyers })),
    ].map((line) => ({ ...line, deal: s.deal, step: s.step_id })),
  );
  const lower = payload.stalled.length + payload.objections.length;
  const waiting = payload.waiting.length;

  return (
    <Stack gap="xl" maw={960}>
      {header}

      <Card withBorder padding="md" bg="gray.0">
        <Group justify="space-between">
          {/* Tabular figures, but allowed to wrap: it's a sentence, not a column. */}
          <Text size="sm" style={{ fontVariantNumeric: "tabular-nums" }}>
            {[
              `${count(waiting)} ${plural(waiting, "buyer")} waiting`,
              `${count(sellerLines.length)} seller ${plural(sellerLines.length, "item")} overdue`,
              `${count(lower)} lower priority`,
            ].join(" · ")}
          </Text>
          <Button component={Link} to="/" size="compact-sm">
            Act on these in Today
          </Button>
        </Group>
      </Card>

      {late > 0 && (
        <Alert color="yellow" variant="light">
          {count(late)} {plural(late, "event")} arrived late for this week. This round-up stays
          as it was; they count in the week they arrived.
        </Alert>
      )}

      <Section
        title="Buyers waiting on you"
        n={payload.waiting.length}
        empty="No one was waiting."
      >
        {payload.waiting.map((w) => (
          <Line
            key={`${w.deal.slug}-${w.buyer.id}`}
            lead={w.buyer.name}
            text={waitingText(w)}
            deal={w.deal}
            days={Math.floor(w.hours / 24)}
            handled={!stillOpen(w.step_id)}
            extra={
              w.also_waiting_on.length > 0
                ? `also waiting on the seller for ${w.also_waiting_on.join(", ")}`
                : null
            }
          />
        ))}
      </Section>

      <Section title="Seller items overdue" n={sellerLines.length} empty="Nothing overdue.">
        {sellerLines.map((s, i) => (
          <Line
            key={i}
            lead={s.what}
            text={s.buyers.length > 0 ? `for ${s.buyers.join(", ")}` : ""}
            deal={s.deal}
            days={s.days}
            handled={!stillOpen(s.step)}
          />
        ))}
      </Section>

      <Section title="Your deals" n={payload.deals.length} empty="You had no active deals.">
        <SimpleGrid cols={{ base: 1, md: 2 }}>
          {payload.deals.map((card, i) => (
            <DealCard
              key={card.deal.slug}
              card={card}
              onToday={card.steps.filter((s) => onToday(s.id)).length}
              digest={digest.data}
              askPulse={i < PULSE_DEALS}
            />
          ))}
        </SimpleGrid>
      </Section>

      {lower > 0 && (
        <Section title="Lower priority" n={lower}>
          {payload.stalled.map((s) => (
            <Line
              key={`s-${s.deal.slug}`}
              lead={s.deal.name}
              text="has gone quiet"
              deal={null}
              link={s.deal.slug}
              days={s.quiet_days}
            />
          ))}
          {payload.objections.map((o) => (
            <Line
              key={`o-${o.deal.slug}`}
              lead={o.deal.name}
              text={`keeps getting passes for ${reasons(o.reasons)}`}
              deal={null}
              link={o.deal.slug}
              days={null}
            />
          ))}
        </Section>
      )}
    </Stack>
  );
}

function Section(props: { title: string; n: number; empty?: string; children: ReactNode }) {
  return (
    <section>
      <Title order={4} mb={4}>
        {props.title}{" "}
        <Text span c="dimmed" fw={400} style={FIGURE}>
          {count(props.n)}
        </Text>
      </Title>
      {props.n === 0 ? (
        <Text size="sm" c="dimmed">
          {props.empty}
        </Text>
      ) : (
        props.children
      )}
    </section>
  );
}

/**
 * One fact, one line: the lead in bold, the rest, the deal, and the days right-aligned.
 * `link`: when the lead is itself a deal's name, it links to that deal.
 */
function Line(props: {
  lead: string;
  text: string;
  deal: { slug: string; name: string } | null;
  link?: string;
  days: number | null;
  handled?: boolean;
  extra?: string | null;
}) {
  const lead = (
    <Text span fw={600} inherit>
      {props.lead}
    </Text>
  );
  return (
    <Group
      wrap="nowrap"
      gap="md"
      py={6}
      opacity={props.handled ? 0.5 : 1}
      style={{ borderBottom: "1px solid var(--mantine-color-gray-2)" }}
    >
      <Box style={{ flex: 1, minWidth: 0 }}>
        <Text size="sm">
          {props.link ? (
            <Anchor component={Link} to={`/deals/${props.link}`} c="inherit" inherit>
              {lead}
            </Anchor>
          ) : (
            lead
          )}{" "}
          {props.text}
          {props.deal && (
            <Text span c="dimmed" inherit>
              {" · "}
              <Anchor component={Link} to={`/deals/${props.deal.slug}`} c="dimmed" inherit>
                {props.deal.name}
              </Anchor>
            </Text>
          )}
          {props.handled && (
            <Text span size="xs" c="dimmed">
              {" "}
              · handled since
            </Text>
          )}
        </Text>
        {props.extra && (
          <Text size="xs" c="dimmed">
            {props.extra}
          </Text>
        )}
      </Box>
      <Text size="sm" w={72} ta="right" c="dimmed" style={FIGURE}>
        {props.days === null ? "" : days(props.days)}
      </Text>
    </Group>
  );
}

const ROWS = [
  ["NDAs", "ndas"],
  ["Buyer-initiated contacts", "contacts"],
  ["Calls", "calls"],
  ["Offers", "offers"],
  ["Passes", "passes"],
] as const;

function DealCard(props: { card: Card_; onToday: number; digest: Digest; askPulse: boolean }) {
  const { card, onToday } = props;
  const stage = STAGES[card.stage]?.label ?? card.stage;
  return (
    <Card withBorder padding="md">
      <Group justify="space-between" wrap="nowrap">
        <Anchor component={Link} to={`/deals/${card.deal.slug}`} fw={600} lineClamp={1}>
          {card.deal.name}
        </Anchor>
        <Text size="xs" c="dimmed">
          {stage}
        </Text>
      </Group>
      <Text size="xs" c="dimmed" mb="xs">
        {why(card)}
      </Text>
      <Table withRowBorders={false} verticalSpacing={1} fz="sm" mb="xs">
        <Table.Thead>
          <Table.Tr>
            <Table.Th />
            <Table.Th ta="right">This week</Table.Th>
            <Table.Th ta="right" c="dimmed">
              Last week
            </Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {ROWS.map(([label, key]) => (
            <Table.Tr key={key}>
              <Table.Td>{label}</Table.Td>
              <Table.Td ta="right" style={FIGURE}>
                {count(card.this_week[key])}
              </Table.Td>
              <Table.Td ta="right" style={FIGURE} c="dimmed">
                {count(card.last_week[key])}
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      <Text size="sm">
        Checklist {card.checklist.received}/{card.checklist.total} received
        {card.pass_themes.length > 0 && ` · passes: ${reasons(card.pass_themes)}`}
      </Text>
      {card.engaged.length > 0 && (
        <Text size="sm" c="dimmed">
          Most engaged: {card.engaged.map((e) => e.buyer.name).join(", ")}
        </Text>
      )}
      <Anchor component={Link} to="/" size="sm" mt="xs">
        {onToday === 0 ? "No open steps" : `${onToday} open ${plural(onToday, "step")} on Today`}
      </Anchor>
      {props.askPulse && <Pulse digest={props.digest} slug={card.deal.slug} />}
    </Card>
  );
}

/** "I know the next best step for this deal", 1-5, once a week (SPEC S1). */
function Pulse({ digest, slug }: { digest: Digest; slug: string }) {
  const { broker } = useBroker();
  const queryClient = useQueryClient();
  const answer = useMutation({
    mutationFn: (score: number) =>
      api(`/digests/${digest.week}/pulse/${slug}`, {
        method: "PUT",
        body: { score },
        brokerId: broker.id,
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["digest", broker.id] }),
  });
  const given = digest.pulses[slug];

  return (
    <Box mt="sm" pt="xs" style={{ borderTop: "1px solid var(--mantine-color-gray-2)" }}>
      {digest.pulse_open ? (
        <Group gap={4}>
          <Text size="xs" c="dimmed" mr={4}>
            I know the next best step here
          </Text>
          {[1, 2, 3, 4, 5].map((score) => (
            <Button
              key={score}
              size="compact-xs"
              w={28}
              variant={given === score ? "filled" : "default"}
              disabled={answer.isPending}
              aria-pressed={given === score}
              title={score === 1 ? "No idea" : score === 5 ? "Certain" : undefined}
              onClick={() => answer.mutate(score)}
            >
              {score}
            </Button>
          ))}
        </Group>
      ) : (
        <Text size="xs" c="dimmed">
          {given === undefined
            ? "Next best step: not answered that week."
            : `Next best step: you answered ${given} of 5.`}
        </Text>
      )}
      {answer.isError && (
        <Text size="xs" c="red">
          {answer.error.message}
        </Text>
      )}
    </Box>
  );
}

/** What a waiting buyer is waiting for, after their name. */
function waitingText(w: DigestPayload["waiting"][number]): string {
  if (w.waiting_for === "promise") return "is waiting on something you promised";
  return w.topic ? `asked about ${w.topic}` : "asked for a call";
}

/** "valuation, owner dependence" */
function reasons(themes: { reason: string }[]): string {
  return themes.map((t) => PASS_REASONS[t.reason] ?? t.reason).join(", ");
}

/** Why the card is where it is: the urgency score, said in words. */
function why(card: Card_): string {
  const { waiting, oldest_seller_days: d, stalled } = card.urgency;
  const parts = [
    waiting > 0 && `${waiting} ${plural(waiting, "buyer")} waiting`,
    d > 0 && `seller item ${days(d)} overdue`,
    stalled && "gone quiet",
  ].filter(Boolean);
  return parts.length ? parts.join(" · ") : "Nothing pressing";
}

/** "buyer" or "buyers" */
function plural(n: number, word: string): string {
  return n === 1 ? word : `${word}s`;
}
