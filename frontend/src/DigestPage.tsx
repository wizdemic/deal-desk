// The weekly round-up (SPEC F2): "On Monday, I want to know in 5 minutes where each of my
// deals stands and what to do first." One frozen digest per week (step 6d), read top to
// bottom: buyers waiting, seller blockers, deal cards by urgency, then lower priority.
//
// The digest's text and numbers are as they were when the week ended. Step actions and the
// pulse are live: a step shows what can be done with it now, or that it's no longer open.

import {
  Alert,
  Anchor,
  Badge,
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
import type { CSSProperties, ReactNode } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router";

import {
  api,
  type DealCard as Card_,
  type Digest,
  type DigestRow,
  type Step,
  type WeekCounts,
} from "./api";
import { useBroker } from "./broker";
import { count, PASS_REASONS, RULES, simDate, STAGES } from "./format";
import { Draft, StepActions, useMySteps } from "./Steps";

const FIGURE: CSSProperties = { fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" };

const METRICS: { key: keyof WeekCounts; label: string }[] = [
  { key: "ndas", label: "NDAs" },
  { key: "contacts", label: "Buyer-initiated contacts" },
  { key: "calls", label: "Calls" },
  { key: "offers", label: "Offers" },
  { key: "passes", label: "Passes" },
];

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
      <Stack gap="xs" maw={560}>
        <Title order={2}>Weekly round-up</Title>
        <Text c="dimmed">
          No round-up yet. Each one is made when a week ends: advance the clock to finish one.
        </Text>
      </Stack>
    );
  }
  if (week === undefined) return <Navigate to={`/digest/${weeks.data[0].week}`} replace />;
  return <WeekDigest week={Number(week)} weeks={weeks.data} />;
}

function WeekDigest({ week, weeks }: { week: number; weeks: DigestRow[] }) {
  const { broker } = useBroker();
  const navigate = useNavigate();
  const digest = useQuery({
    queryKey: ["digest", broker.id, week],
    queryFn: () => api<Digest>(`/digests/${week}`, { brokerId: broker.id }),
  });
  const steps = useMySteps();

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
        w={140}
        allowDeselect={false}
        comboboxProps={{ transitionProps: { duration: 0 } }}
        value={String(week)}
        data={weeks.map((w) => ({ value: String(w.week), label: `Week ${w.week}` }))}
        onChange={(value) => value && navigate(`/digest/${value}`)}
      />
    </Group>
  );

  if (digest.isError) {
    return (
      <Stack>
        {header}
        <Text c="red">{digest.error.message}</Text>
      </Stack>
    );
  }
  if (!digest.data) return header;

  const { payload, late_events: late } = digest.data;

  return (
    <Stack gap="xl" maw={1100}>
      {header}

      {late > 0 && (
        <Alert color="yellow" variant="light">
          {count(late)} {late === 1 ? "event" : "events"} arrived late for this week. This
          round-up stays as it was; they count in the week they arrived.
        </Alert>
      )}

      <Section title="Buyers waiting on you" n={payload.waiting.length} empty="No one is waiting.">
        {payload.waiting.map((w) => (
          <Item
            key={`${w.deal.slug}-${w.buyer.id}`}
            wording={w.wording}
            deal={w.deal}
            draft={w.draft}
            stepId={w.step_id}
            steps={steps.data}
            details={
              w.also_waiting_on.length > 0 ? (
                <Text size="xs" c="dimmed">
                  Also waiting on the seller for: {w.also_waiting_on.join(", ")}
                </Text>
              ) : null
            }
          />
        ))}
      </Section>

      <Section title="Seller-side blockers" n={payload.seller.length} empty="Nothing overdue.">
        {payload.seller.map((s) => (
          <Item
            key={s.deal.slug}
            wording={s.wording}
            deal={s.deal}
            draft={s.draft}
            stepId={s.step_id}
            steps={steps.data}
            details={<Outstanding items={s.items} blockers={s.blockers} />}
          />
        ))}
      </Section>

      <Section title="Your deals" n={payload.deals.length} empty="You have no active deals.">
        <SimpleGrid cols={{ base: 1, lg: 2 }}>
          {payload.deals.map((card) => (
            <DealCard
              key={card.deal.slug}
              card={card}
              digest={digest.data}
              steps={steps.data}
            />
          ))}
        </SimpleGrid>
      </Section>

      {(payload.stalled.length > 0 || payload.objections.length > 0) && (
        <Section title="Lower priority" n={payload.stalled.length + payload.objections.length}>
          {payload.stalled.map((s) => (
            <Item key={`stalled-${s.deal.slug}`} wording={s.wording} deal={s.deal} />
          ))}
          {payload.objections.map((o) => (
            <Item
              key={`objection-${o.deal.slug}`}
              wording={o.wording}
              deal={o.deal}
              draft={o.draft}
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
      <Title order={3} mb="sm">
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
        <Stack gap="sm">{props.children}</Stack>
      )}
    </section>
  );
}

/**
 * One line of the digest: what's going on, on which deal, what to do with its step, and its
 * draft. A line without a step id had none open when the digest was made (the broker had
 * dismissed it, or it's a lower-priority note): it gets no actions.
 */
function Item(props: {
  wording: string;
  deal: { slug: string; name: string };
  draft?: string;
  stepId?: number | null;
  steps?: Map<number, Step>; // the open steps, once loaded
  details?: ReactNode; // more about the line, under its wording
}) {
  const { stepId, steps } = props;
  return (
    <Stack gap={4}>
      <Text size="sm">
        {props.wording}{" "}
        <Anchor component={Link} to={`/deals/${props.deal.slug}`} size="sm" c="dimmed">
          · {props.deal.name}
        </Anchor>
      </Text>
      {props.details}
      {stepId != null && steps && <StepActions step={steps.get(stepId)} />}
      {props.draft && (
        <Draft
          // A live step's current suggestion and the broker's saved words win over the frozen
          // text: the draft box is for acting now.
          suggested={(stepId != null && steps?.get(stepId)?.draft) || props.draft}
          step={stepId != null ? steps?.get(stepId) : undefined}
        />
      )}
    </Stack>
  );
}

/** Everything a seller chase covers, oldest first, with who is waiting on each. */
function Outstanding(props: {
  items: { label: string; days: number; buyers: string[] }[];
  blockers: { description: string; days: number; buyers: string[] }[];
}) {
  const rows = [
    ...props.items.map((i) => ({ what: i.label, days: i.days, buyers: i.buyers })),
    ...props.blockers.map((b) => ({ what: b.description, days: b.days, buyers: b.buyers })),
  ];
  return (
    <Stack gap={0} pl="sm">
      {rows.map((r, n) => (
        <Text key={n} size="xs">
          {r.what},{" "}
          <Text span size="xs" style={FIGURE}>
            {r.days} {r.days === 1 ? "day" : "days"}
          </Text>
          {r.buyers.length > 0 && (
            <Text span size="xs" c="dimmed">
              {" "}
              · for {r.buyers.join(", ")}
            </Text>
          )}
        </Text>
      ))}
    </Stack>
  );
}

function DealCard(props: { card: Card_; digest: Digest; steps?: Map<number, Step> }) {
  const { card, digest, steps } = props;
  const stage = STAGES[card.stage] ?? { label: card.stage, color: "gray" };
  const { checklist } = card;

  return (
    <Card withBorder padding="md">
      <Group justify="space-between" wrap="nowrap" mb="xs">
        <Anchor component={Link} to={`/deals/${card.deal.slug}`} fw={600} lineClamp={1}>
          {card.deal.name}
        </Anchor>
        <Group gap={6} wrap="nowrap">
          <Badge variant="light" color={stage.color}>
            {stage.label}
          </Badge>
          <Badge variant="outline" color="gray" style={FIGURE} title={urgencyWhy(card)}>
            Urgency {card.urgency.score}
          </Badge>
        </Group>
      </Group>

      <Table withRowBorders={false} verticalSpacing={2} fz="sm" mb="xs">
        <Table.Thead>
          <Table.Tr>
            <Table.Th />
            <Table.Th ta="right">This week</Table.Th>
            <Table.Th ta="right">Last week</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {METRICS.map(({ key, label }) => (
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
        Checklist: {checklist.received}/{checklist.total} received, {checklist.verified} verified
      </Text>
      {card.pass_themes.length > 0 && (
        <Text size="sm">
          Passes this week:{" "}
          {card.pass_themes
            .map((t) => `${PASS_REASONS[t.reason] ?? t.reason} (${t.count})`)
            .join(", ")}
        </Text>
      )}
      <Text size="sm" mt="xs" fw={500}>
        Most engaged buyers
      </Text>
      {card.engaged.length === 0 ? (
        <Text size="sm" c="dimmed">
          No one yet.
        </Text>
      ) : (
        card.engaged.map((e) => (
          <Text size="sm" key={e.buyer.id}>
            {e.buyer.name}{" "}
            <Text span size="xs" c="dimmed">
              {engagedWhy(e)}
            </Text>
          </Text>
        ))
      )}

      <Text size="sm" mt="xs" fw={500}>
        Next steps
      </Text>
      {card.steps.length === 0 ? (
        <Text size="sm" c="dimmed">
          None suggested.
        </Text>
      ) : (
        <Stack gap={6}>
          {card.steps.map((s) => (
            <div key={s.id}>
              <Text size="sm">
                <Text span size="xs" c="dimmed">
                  {RULES[s.rule_id]}:{" "}
                </Text>
                {s.wording}
              </Text>
              {steps && <StepActions step={steps.get(s.id)} />}
            </div>
          ))}
        </Stack>
      )}

      <Pulse digest={digest} slug={card.deal.slug} />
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
    <Stack gap={4} mt="md" pt="sm" style={{ borderTop: "1px solid var(--mantine-color-gray-3)" }}>
      <Text size="sm">I know the next best step for this deal</Text>
      {digest.pulse_open ? (
        <Group gap={4}>
          {[1, 2, 3, 4, 5].map((score) => (
            <Button
              key={score}
              size="compact-sm"
              w={36}
              variant={given === score ? "filled" : "default"}
              disabled={answer.isPending}
              aria-pressed={given === score}
              onClick={() => answer.mutate(score)}
            >
              {score}
            </Button>
          ))}
          <Text size="xs" c="dimmed" ml="xs">
            1 = no idea, 5 = certain
          </Text>
        </Group>
      ) : (
        <Text size="sm" c="dimmed">
          {given === undefined ? "Not answered that week." : `You answered ${given}.`}
        </Text>
      )}
      {answer.isError && (
        <Text size="xs" c="red">
          {answer.error.message}
        </Text>
      )}
    </Stack>
  );
}

function urgencyWhy(card: Card_): string {
  const { waiting, oldest_seller_days: days, stalled } = card.urgency;
  const parts = [
    waiting > 0 && `${waiting} waiting on you`,
    days > 0 && `seller item ${days} days overdue`,
    stalled && "gone quiet",
  ].filter(Boolean);
  return parts.length ? parts.join(", ") : "Nothing pressing";
}

function engagedWhy(e: Card_["engaged"][number]): string {
  const parts = [
    e.contacts > 0 && `started contact ${e.contacts}×`,
    e.questions > 0 && `${e.questions} ${e.questions === 1 ? "question" : "questions"}`,
    e.calls > 0 && `${e.calls} ${e.calls === 1 ? "call" : "calls"}`,
  ].filter(Boolean);
  return parts.join(", ");
}
