// Next steps (SPEC F2): acting on a step, and showing its draft. Used by the weekly digest
// now and the Today view next (step 6f).
//
// Dealdesk drafts, the broker sends (principle 1): a draft is shown with a Copy button for
// the broker to paste into their own channel, never sent from here.

import { Badge, Button, CopyButton, Group, Menu, Paper, Text, Textarea } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, type DismissReason, type Step, type StepInput } from "./api";
import { useBroker } from "./broker";
import { useClock } from "./ClockBar";
import { DISMISS_REASONS, simDatePlus, simDay, STEP_STATUSES } from "./format";

/** The acting broker's open steps. Fetching them also syncs them with the latest data. */
function myStepsQuery(brokerId: number) {
  return {
    queryKey: ["steps", brokerId],
    queryFn: () => api<Step[]>("/steps?scope=mine", { brokerId }),
  };
}

export function useMyStepList() {
  const { broker } = useBroker();
  return useQuery(myStepsQuery(broker.id));
}

/** The same steps, by id. Still one fetch: TanStack Query runs `select` per caller. */
export function useMySteps() {
  const { broker } = useBroker();
  return useQuery({
    ...myStepsQuery(broker.id),
    select: (steps: Step[]) => new Map(steps.map((s) => [s.id, s])),
  });
}

/**
 * What the broker can do with an open step. `step` is undefined when it's no longer open:
 * done, dismissed, or resolved by itself since the digest was made.
 */
export function StepActions({ step }: { step: Step | undefined }) {
  const queryClient = useQueryClient();
  const clock = useClock();
  const move = useMutation({
    mutationFn: (body: StepInput) => api<Step>(`/steps/${step?.id}`, { method: "PUT", body }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["steps"] }),
  });

  if (step === undefined) {
    return (
      <Text size="xs" c="dimmed">
        No longer open
      </Text>
    );
  }
  const status = STEP_STATUSES[step.status];
  const now = clock.data?.sim_now;
  const busy = move.isPending;

  return (
    <Group gap={6} wrap="wrap">
      {step.status !== "proposed" && (
        <Badge size="sm" variant="light" color={status.color}>
          {step.status === "snoozed" && step.snooze_until
            ? `Snoozed until ${simDay(step.snooze_until, now)}`
            : status.label}
        </Badge>
      )}
      {step.status === "proposed" && (
        <Button
          size="compact-xs"
          disabled={busy}
          onClick={() => move.mutate({ status: "accepted" })}
        >
          I'll do it
        </Button>
      )}
      {step.status === "snoozed" ? (
        <Button
          size="compact-xs"
          variant="default"
          disabled={busy}
          onClick={() => move.mutate({ status: "proposed" })}
        >
          Bring back now
        </Button>
      ) : (
        <>
          <Button
            size="compact-xs"
            variant="default"
            disabled={busy}
            onClick={() => move.mutate({ status: "done" })}
          >
            Done
          </Button>
          {now && (
            <Menu transitionProps={{ duration: 0 }} position="bottom-start">
              <Menu.Target>
                <Button size="compact-xs" variant="default" disabled={busy}>
                  Snooze ▾
                </Button>
              </Menu.Target>
              <Menu.Dropdown>
                {[7, 14].map((days) => (
                  <Menu.Item
                    key={days}
                    onClick={() =>
                      move.mutate({ status: "snoozed", snooze_until: simDatePlus(now, days) })
                    }
                  >
                    Until {simDay(simDatePlus(now, days), now)}
                  </Menu.Item>
                ))}
              </Menu.Dropdown>
            </Menu>
          )}
        </>
      )}
      <Menu transitionProps={{ duration: 0 }} position="bottom-start">
        <Menu.Target>
          <Button size="compact-xs" variant="subtle" color="gray" disabled={busy}>
            Dismiss ▾
          </Button>
        </Menu.Target>
        <Menu.Dropdown>
          <Menu.Label>Why?</Menu.Label>
          {(Object.keys(DISMISS_REASONS) as DismissReason[]).map((reason) => (
            <Menu.Item
              key={reason}
              onClick={() => move.mutate({ status: "dismissed", dismiss_reason: reason })}
            >
              {DISMISS_REASONS[reason]}
            </Menu.Item>
          ))}
        </Menu.Dropdown>
      </Menu>
      {move.isError && (
        <Text size="xs" c="red">
          {move.error.message}
        </Text>
      )}
    </Group>
  );
}

/**
 * A draft message, hidden until asked for. The broker can put it in their own words right
 * here ("my voice"), then copy it. With an open `step`, Save keeps their words on the step
 * and "Back to suggested" drops them; without one (a lower-priority line), edits last only
 * until the page is left.
 */
export function Draft({ suggested, step }: { suggested: string; step?: Step }) {
  const queryClient = useQueryClient();
  const clock = useClock();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState<string | null>(null); // unsaved edits, if any
  const save = useMutation({
    mutationFn: (text: string | null) =>
      api<Step>(`/steps/${step?.id}/draft`, { method: "PUT", body: { text } }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["steps"] });
      setTyped(null);
    },
  });

  if (!open) {
    return (
      <Group gap="xs">
        <Button size="compact-xs" variant="subtle" onClick={() => setOpen(true)}>
          Show draft
        </Button>
        {step?.draft_edited && (
          <Text size="xs" c="dimmed">
            in your words
          </Text>
        )}
      </Group>
    );
  }

  const saved = step?.draft_edited ?? null;
  const text = typed ?? saved ?? suggested;
  const unsaved = typed !== null && typed !== (saved ?? suggested);
  const ownWords = saved !== null || unsaved;

  return (
    <Paper withBorder p="sm" bg="gray.0">
      <Textarea
        aria-label="Draft message"
        autosize
        minRows={4}
        maxRows={20}
        maxLength={10_000}
        value={text}
        onChange={(event) => setTyped(event.currentTarget.value)}
      />
      <Group gap="xs" mt="xs">
        <CopyButton value={text}>
          {({ copied, copy }) => (
            <Button size="compact-xs" variant={copied ? "light" : "filled"} onClick={copy}>
              {copied ? "Copied" : "Copy"}
            </Button>
          )}
        </CopyButton>
        {step && unsaved && (
          <Button
            size="compact-xs"
            variant="default"
            disabled={save.isPending}
            onClick={() => save.mutate(typed)}
          >
            Save my words
          </Button>
        )}
        {ownWords && (
          <Button
            size="compact-xs"
            variant="subtle"
            color="gray"
            disabled={save.isPending}
            onClick={() => (step && saved !== null ? save.mutate(null) : setTyped(null))}
          >
            Back to suggested
          </Button>
        )}
        <Button size="compact-xs" variant="subtle" color="gray" onClick={() => setOpen(false)}>
          Hide
        </Button>
      </Group>
      <Text size="xs" c="dimmed" mt={4}>
        {!step
          ? "Edits here aren't saved: this line has no open step."
          : unsaved
            ? "Not saved yet."
            : saved !== null && step.draft_edited_at
              ? `Your words, saved ${simDay(step.draft_edited_at, clock.data?.sim_now)}.`
              : "Suggested from the template. Edit it before you copy, if you like."}
      </Text>
      {save.isError && (
        <Text size="xs" c="red">
          {save.error.message}
        </Text>
      )}
    </Paper>
  );
}
