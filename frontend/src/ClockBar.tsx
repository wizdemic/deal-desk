// The sim clock in the header: today's sim date and the "Advance to week N" button (F0.2).

import { Button, Group, Text } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type AdvanceResult, type Clock } from "./api";
import { simDate } from "./format";

/** The sim clock. Every caller shares one cached query, so only the first one fetches. */
export function useClock() {
  return useQuery({ queryKey: ["clock"], queryFn: () => api<Clock>("/clock") });
}

export function ClockBar() {
  const queryClient = useQueryClient();
  const clock = useClock();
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
        {simDate(clock.data.sim_now)} · start of week {nextWeek}
      </Text>
      {/* No loading spinner: a week releases in well under 300 ms, so it would only flash. */}
      <Button
        size="xs"
        disabled={advance.isPending}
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
