// Today, the home page (SPEC F2): what needs the broker now, without reading the round-up.
//
// "Do now" is two lists, both live (they re-sync every time they're fetched):
// - buyers waiting on you: R1 steps, suggested or taken on, longest wait first;
// - what you said you'd do: every other step you accepted, oldest first. There are no due
//   dates in slice 1, so every accepted step counts as due.
// Other suggestions stay in the round-up; Today only links to them. The review-queue count
// in SPEC arrives with file imports (slice 2). The quick-log bar is in the header on every page.

import { Anchor, Group, Stack, Text, Title } from "@mantine/core";
import type { CSSProperties, ReactNode } from "react";
import { Link } from "react-router";

import type { Step } from "./api";
import { useClock } from "./ClockBar";
import { count, simDate } from "./format";
import { Draft, StepActions, useMyStepList } from "./Steps";

const FIGURE: CSSProperties = { fontVariantNumeric: "tabular-nums" };

export function TodayPage() {
  const clock = useClock();
  const steps = useMyStepList();

  const header = (
    <div>
      <Title order={2}>Today</Title>
      {clock.data && (
        <Text size="sm" c="dimmed">
          {simDate(clock.data.sim_now)}, start of week {clock.data.current_week + 1}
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
  if (!steps.data) return header; // no spinner: it answers in milliseconds

  const open = steps.data.filter((s) => s.status === "proposed" || s.status === "accepted");
  const waiting = open
    .filter((s) => s.rule_id === "R1")
    .sort((a, b) => byTime(a.since, b.since) || a.id - b.id);
  const promised = open
    .filter((s) => s.rule_id !== "R1" && s.status === "accepted")
    .sort((a, b) => byTime(a.status_changed_at, b.status_changed_at) || a.id - b.id);
  const others = open.filter((s) => s.rule_id !== "R1" && s.status === "proposed").length;

  return (
    <Stack gap="xl" maw={800}>
      {header}

      <List
        title="Buyers waiting on you"
        steps={waiting}
        empty="No buyer is waiting on a reply."
      />
      <List
        title="What you said you'd do"
        steps={promised}
        empty="Nothing taken on. Accept a suggestion in the round-up and it shows here."
      />

      <Group gap="lg">
        <Anchor component={Link} to="/digest">
          This week's round-up
          {others > 0 && (
            <Text span c="dimmed" style={FIGURE}>
              {" "}
              ({count(others)} more {others === 1 ? "suggestion" : "suggestions"})
            </Text>
          )}
        </Anchor>
        <Anchor component={Link} to="/deals">
          Deals
        </Anchor>
        <Anchor component={Link} to="/campaigns">
          Campaigns
        </Anchor>
      </Group>
    </Stack>
  );
}

function List(props: { title: string; steps: Step[]; empty: ReactNode }) {
  return (
    <section>
      <Title order={3} mb="sm">
        {props.title}{" "}
        <Text span c="dimmed" fw={400} style={FIGURE}>
          {count(props.steps.length)}
        </Text>
      </Title>
      {props.steps.length === 0 ? (
        <Text size="sm" c="dimmed">
          {props.empty}
        </Text>
      ) : (
        <Stack gap="md">
          {props.steps.map((step) => (
            <Stack key={step.id} gap={4}>
              <Text size="sm">
                {step.wording}{" "}
                <Anchor component={Link} to={`/deals/${step.deal.slug}`} size="sm" c="dimmed">
                  · {step.deal.name}
                </Anchor>
              </Text>
              <StepActions step={step} />
              {step.draft && <Draft suggested={step.draft} step={step} />}
            </Stack>
          ))}
        </Stack>
      )}
    </section>
  );
}

/** Oldest first; a missing time sorts last. */
function byTime(a: string | null, b: string | null): number {
  if (a === b) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  return a < b ? -1 : 1; // ISO times in one zone compare as strings
}
