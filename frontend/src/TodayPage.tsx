// Today, the home page (SPEC F2): the broker's work list. Every open step, not only buyers
// waiting, grouped by the kind of work: buyers waiting, seller chases, other suggestions.
// In each group, steps the broker took on come first, then the longest wait.
//
// The list is live: fetching it re-syncs the steps with the latest data. Snoozed steps stay
// out until their date. "Nothing needs you" is a real state, said plainly. Chat imports waiting
// in review get one line, linking to the queue. Log is in the header on every page.

import { Anchor, Stack, Text, Title } from "@mantine/core";
import { Link } from "react-router";

import type { RuleId, Step } from "./api";
import { useClock } from "./ClockBar";
import { count, FIGURE } from "./format";
import { useReviewCount } from "./ReviewPage";
import { StepRow, waitedDays } from "./StepRow";
import { useMyStepList } from "./Steps";

const GROUPS: { title: string; rules: RuleId[]; empty: string; one: string; many: string }[] = [
  {
    title: "Buyers waiting on you",
    rules: ["R1"],
    empty: "No buyer is waiting on a reply.",
    one: "buyer waiting",
    many: "buyers waiting",
  },
  {
    title: "Chase the seller",
    rules: ["R3", "R5"],
    empty: "Nothing overdue from sellers.",
    one: "seller chase",
    many: "seller chases",
  },
  {
    title: "Other suggestions",
    rules: ["R2", "R4", "R6", "R7", "R8"],
    empty: "", // an empty group is left out
    one: "other suggestion",
    many: "other suggestions",
  },
];

export function TodayPage() {
  const clock = useClock();
  const steps = useMyStepList();
  const review = useReviewCount().data ?? 0;
  const now = clock.data?.sim_now;

  const header = (
    <div>
      <Title order={2}>Today</Title>
      {clock.data && (
        <Text size="sm" c="dimmed">
          Start of week {clock.data.current_week + 1}
        </Text>
      )}
    </div>
  );
  if (steps.isError) {
    return (
      <Stack>
        {header}
        <Text c="red">{steps.error.message}</Text>
      </Stack>
    );
  }
  if (!steps.data || !now) return header; // no spinner: it answers in milliseconds

  const open = steps.data.filter((s) => s.status === "proposed" || s.status === "accepted");
  const order = (a: Step, b: Step) =>
    Number(b.status === "accepted") - Number(a.status === "accepted") ||
    (waitedDays(b, now) ?? 0) - (waitedDays(a, now) ?? 0) ||
    a.id - b.id;
  const groups = GROUPS.map((g) => ({
    ...g,
    steps: open.filter((s) => g.rules.includes(s.rule_id)).sort(order),
  }));
  const summary = groups
    .filter((g) => g.steps.length > 0)
    .map((g) => `${g.steps.length} ${g.steps.length === 1 ? g.one : g.many}`)
    .join(" · ");

  return (
    <Stack gap="xl" maw={960}>
      <div>
        {header}
        <Text size="sm" mt={4} style={FIGURE}>
          {summary || (review === 0 ? "Nothing needs you right now." : "No steps right now.")}
        </Text>
        {review > 0 && (
          <Anchor component={Link} to="/review" size="sm" style={FIGURE}>
            {review === 1 ? "1 chat import item" : `${count(review)} chat import items`} to review
          </Anchor>
        )}
      </div>
      {groups
        .filter((g) => g.steps.length > 0 || g.empty)
        .map((g) => (
          <section key={g.title}>
            <Title order={4} mb={4}>
              {g.title}{" "}
              <Text span c="dimmed" fw={400} style={FIGURE}>
                {g.steps.length}
              </Text>
            </Title>
            {g.steps.length === 0 ? (
              <Text size="sm" c="dimmed">
                {g.empty}
              </Text>
            ) : (
              g.steps.map((step) => <StepRow key={step.id} step={step} now={now} />)
            )}
          </section>
        ))}
      <Anchor component={Link} to="/digest" size="sm">
        How the week went: the round-up
      </Anchor>
    </Stack>
  );
}
