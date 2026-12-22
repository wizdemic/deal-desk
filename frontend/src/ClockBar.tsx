// The simulator's controls in the header (SPEC F0.1, F0.2), kept visibly apart from the
// broker's work: a grey group labelled Demo, with the sim week, "Play week N", and who you're
// acting as. Below 1200 px the date and the "Acting as" label go (the week is enough, and the
// switcher keeps its name for screen readers), so the header fits on one row down to 1024 px.
// After the last scripted week it says the script has finished instead of offering a week that
// holds nothing.

import { Button, Group, Text } from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type AdvanceResult, type Clock } from "./api";
import { BrokerSwitcher } from "./broker";
import { simDay } from "./format";

/** The seeded script's length (SPEC §9). The API doesn't expose it yet. */
export const SIM_WEEKS = 8;

/** The sim clock. Every caller shares one cached query, so only the first one fetches. */
export function useClock() {
  return useQuery({ queryKey: ["clock"], queryFn: () => api<Clock>("/clock") });
}

export function ClockBar() {
  const queryClient = useQueryClient();
  const clock = useClock();
  const roomy = useMediaQuery("(min-width: 1200px)");
  const advance = useMutation({
    mutationFn: (week: number) =>
      api<AdvanceResult>("/clock/advance", { method: "POST", body: { week } }),
    // Everything may have changed: refetch every query on the page.
    onSuccess: () => queryClient.invalidateQueries(),
  });

  if (!clock.data) return null;
  const finished = clock.data.current_week >= SIM_WEEKS;
  const next = clock.data.current_week + 1; // "now" is the start of this week

  return (
    <Group
      gap="sm"
      wrap="nowrap"
      px="sm"
      py={4}
      style={{ background: "var(--mantine-color-gray-1)", borderRadius: 8 }}
    >
      <Text size="xs" c="dimmed" fw={600} tt="uppercase">
        Demo
      </Text>
      <Text size="sm" style={{ whiteSpace: "nowrap" }}>
        {finished
          ? `Week ${SIM_WEEKS} of ${SIM_WEEKS} · script finished`
          : `Week ${next} of ${SIM_WEEKS}`}
        {roomy && (
          <Text span size="sm" c="dimmed">
            {" "}
            · {simDay(clock.data.sim_now)}
          </Text>
        )}
      </Text>
      {!finished && (
        // No loading spinner: a week releases in well under 300 ms, so it would only flash.
        <Button
          size="compact-sm"
          variant="default"
          disabled={advance.isPending}
          onClick={() => advance.mutate(next)}
          title={`Play out week ${next}: release everything scripted to happen in it`}
        >
          {roomy ? `Play week ${next}` : "Next week"}
        </Button>
      )}
      {advance.isError && (
        <Text size="xs" c="red" title={advance.error.message} style={{ whiteSpace: "nowrap" }}>
          Couldn't advance
        </Text>
      )}
      {roomy && (
        <Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>
          Acting as
        </Text>
      )}
      <BrokerSwitcher w={roomy ? 180 : 150} />
    </Group>
  );
}
