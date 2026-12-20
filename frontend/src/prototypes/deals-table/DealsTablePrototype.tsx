// break-ui harness for the Deals table. "demo" is the real API; the other states swap the
// data at the boundary: a separate query cache pre-filled with a fixture, so DealsPage and
// BrokerProvider run unchanged and simply never fetch.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useMemo } from "react";
import { Navigate, useParams } from "react-router";

import type { DealRow } from "../../api";
import { BrokerProvider } from "../../broker";
import { DealsPage } from "../../DealsPage";
import { DataToggle } from "../DataToggle";
import { ONE, THOUSAND, WORST, WORST_BROKERS } from "./fixtures";

const FIXTURES: Record<string, DealRow[]> = {
  worst: WORST,
  empty: [],
  one: ONE,
  "1000-rows": THOUSAND,
};
const STATES = ["demo", ...Object.keys(FIXTURES)];

export function DealsTablePrototype() {
  const { state } = useParams();
  // Always have a state in the path, so the toggle's "../<state>" links resolve beside it.
  if (!state) return <Navigate to="worst" relative="path" replace />;
  if (!STATES.includes(state)) return <Navigate to="../worst" relative="path" replace />;
  return (
    <>
      {state === "demo" ? <DealsPage /> : <Seeded key={state} rows={FIXTURES[state]} />}
      <DataToggle states={STATES} current={state} />
    </>
  );
}

function Seeded({ rows }: { rows: DealRow[] }) {
  const client = useMemo(() => {
    const seeded = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
    seeded.setQueryData(["brokers"], WORST_BROKERS);
    for (const broker of WORST_BROKERS) {
      for (const scope of ["mine", "firm"]) seeded.setQueryData(["deals", broker.id, scope], rows);
    }
    return seeded;
  }, [rows]);
  return (
    <QueryClientProvider client={client}>
      <BrokerProvider>
        <DealsPage />
      </BrokerProvider>
    </QueryClientProvider>
  );
}
