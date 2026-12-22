// The acting broker: who you are working as, until login exists (SPEC F0.1).
// The choice is remembered in the browser, so a reload keeps it.

import { Alert, Select } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { createContext, useContext, useState, type ReactNode } from "react";

import { api, type Broker } from "./api";

const STORAGE_KEY = "dealdesk.brokerId";

type BrokerContext = {
  broker: Broker; // the acting broker
  brokers: Broker[]; // everyone in the firm, for the switcher
  setBrokerId: (id: number) => void;
};

const Context = createContext<BrokerContext | null>(null);

/** Loads the brokers, then renders `children` once an acting broker is known. */
export function BrokerProvider({ children }: { children: ReactNode }) {
  const [chosenId, setChosenId] = useState(() => Number(localStorage.getItem(STORAGE_KEY)));
  const brokers = useQuery({ queryKey: ["brokers"], queryFn: () => api<Broker[]>("/brokers") });

  // No spinner while loading: the API answers in milliseconds, so one would only flash.
  if (brokers.isPending) return null;
  if (brokers.isError) {
    return (
      <Alert color="red" title="Can't reach the Dealdesk API" m="xl">
        {brokers.error.message}. Is the API running on port 8000?
      </Alert>
    );
  }
  if (brokers.data.length === 0) {
    return (
      <Alert color="yellow" title="No brokers yet" m="xl">
        The database is empty. Run <code>python scripts/seed.py</code> in backend/.
      </Alert>
    );
  }

  // A remembered broker may be gone (e.g. after a reset): fall back to the first one.
  const broker = brokers.data.find((b) => b.id === chosenId) ?? brokers.data[0];
  const setBrokerId = (id: number) => {
    localStorage.setItem(STORAGE_KEY, String(id));
    setChosenId(id);
  };
  return (
    <Context.Provider value={{ broker, brokers: brokers.data, setBrokerId }}>
      {children}
    </Context.Provider>
  );
}

/** The acting broker and the switcher's data. Only works inside BrokerProvider. */
export function useBroker(): BrokerContext {
  const context = useContext(Context);
  if (context === null) throw new Error("useBroker must be used inside BrokerProvider");
  return context;
}

/** "Act as broker" dropdown for the header. */
export function BrokerSwitcher({ w = 180 }: { w?: number }) {
  const { broker, brokers, setBrokerId } = useBroker();
  return (
    <Select
      aria-label="Act as broker"
      w={w}
      allowDeselect={false}
      data={brokers.map((b) => ({ value: String(b.id), label: b.name }))}
      value={String(broker.id)}
      onChange={(value) => value !== null && setBrokerId(Number(value))}
    />
  );
}
