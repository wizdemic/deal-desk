// The acting broker's open next steps (SPEC F2), shared by Today, the round-up and deal pages.
// Showing and acting on a step is StepRow's job.

import { useQuery } from "@tanstack/react-query";

import { api, type Step } from "./api";
import { useBroker } from "./broker";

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
