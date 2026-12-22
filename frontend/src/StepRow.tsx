// One open step as one compact row (SPEC F2): who (bold), what, which deal, how long it has
// waited (a right-aligned figure), and one primary action. Reply opens the draft under the row.
// Snooze and Dismiss live in a "⋯" menu: rarely used, so they don't compete with Reply.
//
// For now the broker copies the draft into their own channel. Sending from Dealdesk, on the
// buyer's channel, arrives in slice 2 (SPEC F0.11).

import { Anchor, Box, Button, CopyButton, Group, Menu, Paper, Text, Textarea } from "@mantine/core";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { api, type DismissReason, type Step, type StepInput } from "./api";
import {
  days,
  daysBetween,
  DISMISS_REASONS,
  FIGURE,
  simDatePlus,
  simDay,
  STALE_DAYS,
} from "./format";

const PLACEHOLDER = /\[[^\]\n]+\]/; // a "[Your answer.]" the broker has to fill in

/** The wording without its "55 days ago" / "overdue up to 55 days": the row shows days apart. */
function shorten(wording: string): string {
  return wording
    .replace(/ \d+ days? ago/, "")
    .replace(/: overdue up to \d+ days?/, "")
    .replace(/ for \d+ days?/, "");
}

/** How long it has waited: from `since`, else the first "N days" in the wording. */
export function waitedDays(step: Step, now: string): number | null {
  if (step.since) return daysBetween(step.since, now);
  const match = step.wording.match(/(\d+) days?/);
  return match ? Number(match[1]) : null;
}

/** The text with its subject in bold: the buyer's name, or the item a seller chase is for. */
function WithName({ text, name }: { text: string; name?: string }) {
  const chase = text.match(/^(Chase the seller for )(.+?)(, wanted by .*)?$/);
  if (chase) {
    return (
      <>
        {chase[1]}
        <Text span fw={600} inherit>
          {chase[2]}
        </Text>
        {chase[3] ?? ""}
      </>
    );
  }
  if (!name || !text.includes(name)) return <>{text}</>;
  const [before, ...after] = text.split(name);
  return (
    <>
      {before}
      <Text span fw={600} inherit>
        {name}
      </Text>
      {after.join(name)}
    </>
  );
}

/** Moves a step to a new status. Every step list refetches, so the row leaves at once. */
function useMoveStep(stepId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: StepInput) => api<Step>(`/steps/${stepId}`, { method: "PUT", body }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["steps"] }),
  });
}

/** `now`: the sim clock's time. `showDeal`: false on a deal's own page, where it's obvious. */
export function StepRow(props: { step: Step; now: string; showDeal?: boolean }) {
  const { step, now, showDeal = true } = props;
  const move = useMoveStep(step.id);
  const [open, setOpen] = useState(false);
  const waited = waitedDays(step, now);
  const busy = move.isPending;
  const primary = step.draft
    ? { label: step.rule_id === "R1" ? "Reply" : "Write to seller", run: () => setOpen(!open) }
    : step.status === "proposed"
      ? { label: "I'll do it", run: () => move.mutate({ status: "accepted" }) }
      : null;

  return (
    <Box py={10} style={{ borderBottom: "1px solid var(--mantine-color-gray-2)" }}>
      <Group wrap="nowrap" align="flex-start" gap="md">
        <Box style={{ flex: 1, minWidth: 0 }}>
          <Text size="sm">
            <WithName text={shorten(step.wording)} name={step.buyer?.name} />
          </Text>
          <Text size="xs" c="dimmed">
            {showDeal && (
              <>
                <Anchor component={Link} to={`/deals/${step.deal.slug}`} size="xs" c="dimmed">
                  {step.deal.name}
                </Anchor>
                {" · "}
              </>
            )}
            {step.status === "accepted" ? "You took this on" : "Suggested"}
            {step.draft_edited && " · draft in your words"}
          </Text>
          {move.isError && (
            <Text size="xs" c="red">
              {move.error.message}
            </Text>
          )}
        </Box>
        <Text
          size="sm"
          w={72}
          ta="right"
          style={FIGURE}
          c={waited !== null && waited > STALE_DAYS ? "orange.8" : "dimmed"}
          title="How long it has waited"
        >
          {waited === null ? "" : days(waited)}
        </Text>
        <Group gap={6} wrap="nowrap" w={210} justify="flex-end">
          {primary && (
            // Light, not filled: a column of filled buttons would all shout at once.
            <Button
              size="compact-sm"
              variant={open ? "filled" : "light"}
              disabled={busy}
              onClick={primary.run}
            >
              {primary.label}
            </Button>
          )}
          <Button
            size="compact-sm"
            variant="default"
            disabled={busy}
            onClick={() => move.mutate({ status: "done" })}
          >
            Done
          </Button>
          <Menu position="bottom-end">
            <Menu.Target>
              <Button
                size="compact-sm"
                variant="subtle"
                color="gray"
                disabled={busy}
                aria-label="More actions"
              >
                ⋯
              </Button>
            </Menu.Target>
            <Menu.Dropdown>
              {step.draft && step.status === "proposed" && (
                <Menu.Item onClick={() => move.mutate({ status: "accepted" })}>
                  I'll do it later
                </Menu.Item>
              )}
              <Menu.Label>Snooze</Menu.Label>
              {[7, 14].map((n) => (
                <Menu.Item
                  key={n}
                  onClick={() =>
                    move.mutate({ status: "snoozed", snooze_until: simDatePlus(now, n) })
                  }
                >
                  Until {simDay(simDatePlus(now, n), now)}
                </Menu.Item>
              ))}
              <Menu.Divider />
              <Menu.Label>Dismiss: why?</Menu.Label>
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
        </Group>
      </Group>
      {open && step.draft && (
        <DraftBox step={step} suggested={step.draft} now={now} onClose={() => setOpen(false)} />
      )}
    </Box>
  );
}

/**
 * The draft, opened by Reply. The broker can put it in their own words ("my voice"): Save keeps
 * them on the step, "Back to suggested" drops them. A "[Your answer.]" placeholder is selected
 * on open, so typing replaces it; Copy refuses once while one is left, so it never reaches a
 * buyer by accident.
 */
function DraftBox(props: { step: Step; suggested: string; now: string; onClose: () => void }) {
  const { step, suggested, now, onClose } = props;
  const queryClient = useQueryClient();
  const [typed, setTyped] = useState<string | null>(null); // unsaved edits, if any
  const [warned, setWarned] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);
  const save = useMutation({
    mutationFn: (text: string | null) =>
      api<Step>(`/steps/${step.id}/draft`, { method: "PUT", body: { text } }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["steps"] });
      setTyped(null);
    },
  });

  const saved = step.draft_edited;
  const text = typed ?? saved ?? suggested;
  const unsaved = typed !== null && typed !== (saved ?? suggested);
  const ownWords = saved !== null || unsaved;
  const placeholder = text.match(PLACEHOLDER);

  // Once, on open: select the placeholder so the broker can type straight over it.
  const firstText = useRef(text);
  useLayoutEffect(() => {
    const match = firstText.current.match(PLACEHOLDER);
    if (box.current && match?.index !== undefined) {
      box.current.focus();
      box.current.setSelectionRange(match.index, match.index + match[0].length);
    }
  }, []);

  return (
    <Paper withBorder p="sm" mt="xs" bg="gray.0">
      <Textarea
        ref={box}
        aria-label="Draft message"
        autosize
        minRows={4}
        maxRows={16}
        maxLength={10_000}
        value={text}
        onChange={(event) => {
          setTyped(event.currentTarget.value);
          setWarned(false);
        }}
      />
      <Group gap="xs" mt="xs">
        <CopyButton value={text}>
          {({ copied, copy }) => (
            <Button
              size="compact-sm"
              variant={copied ? "light" : "filled"}
              onClick={() => (placeholder && !warned ? setWarned(true) : copy())}
            >
              {copied ? "Copied" : warned ? "Copy anyway" : "Copy"}
            </Button>
          )}
        </CopyButton>
        {unsaved && (
          <Button
            size="compact-sm"
            variant="default"
            disabled={save.isPending}
            onClick={() => save.mutate(typed)}
          >
            Save my words
          </Button>
        )}
        {ownWords && (
          <Button
            size="compact-sm"
            variant="subtle"
            color="gray"
            disabled={save.isPending}
            onClick={() => (saved !== null ? save.mutate(null) : setTyped(null))}
          >
            Back to suggested
          </Button>
        )}
        <Button size="compact-sm" variant="subtle" color="gray" onClick={onClose}>
          Close
        </Button>
      </Group>
      <Text size="xs" c={warned || save.isError ? "orange.8" : "dimmed"} mt={4}>
        {save.isError
          ? save.error.message
          : warned
            ? `Still has ${placeholder?.[0]}: fill it in before sending.`
            : placeholder
              ? "Type to replace the highlighted part."
              : unsaved
                ? "Not saved yet."
                : saved !== null && step.draft_edited_at
                  ? `Your words, saved ${simDay(step.draft_edited_at, now)}.`
                  : "Suggested from the template. Edit it before you copy, if you like."}
      </Text>
    </Paper>
  );
}
