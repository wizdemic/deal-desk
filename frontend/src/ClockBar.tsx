// The sim clock in the header: today's sim date and the "Advance to week N" button (F0.2).

import { Button, Group, Text } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type AdvanceResult, type Clock } from "./api";

const DATE = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC", // sim times are UTC; don't shift them into the browser's zone
});

export function ClockBar() {
  const queryClient = useQueryClient();
  const clock = useQuery({ queryKey: ["clock"], queryFn: () => api<Clock>("/clock") });
  const advance = useMutation({
    mutationFn: (week: number) =>
      api<AdvanceResult>("/clock/advance", { method: "POST", body: { week } }),
    // Everything may have changed: refetch every query on the page.
    onSuccess: () => queryClient.invalidateQueries(),
  });

  if (!clock.data) return null;
  const nextWeek = clock.data.current_week + 1; // "now" is the start of this week
  const released = advance.data ? total(advance.data.released) : null;

  return (
    <Group gap="sm">
      <Text size="sm">
        {DATE.format(new Date(clock.data.sim_now))} · start of week {nextWeek}
      </Text>
      <Button
        size="xs"
        loading={advance.isPending}
        onClick={() => advance.mutate(nextWeek)}
        title={`Play out week ${nextWeek}: release everything scripted to happen in it`}
      >
        Advance to week {nextWeek}
      </Button>
      {released !== null && (
        <Text size="xs" c="dimmed">
          {released} updates arrived
        </Text>
      )}
      {advance.isError && (
        <Text size="xs" c="red">
          {advance.error.message}
        </Text>
      )}
    </Group>
  );
}

function total(counts: Record<string, number>): number {
  return Object.values(counts).reduce((sum, n) => sum + n, 0);
}
