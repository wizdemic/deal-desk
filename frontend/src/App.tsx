// The app's frame: header (name, clock, broker switcher) and the pages under it.

import { AppShell, Group, Text, Title } from "@mantine/core";
import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router";

import { BrokerProvider, BrokerSwitcher } from "./broker";
import { ClockBar } from "./ClockBar";
import { DealPage } from "./DealPage";
import { DealsPage } from "./DealsPage";
import { QuickLog } from "./QuickLog";

// Stress tests and design prototypes: loaded only in dev, so the production build leaves them out.
const Prototypes = import.meta.env.DEV ? lazy(() => import("./prototypes")) : null;

export function App() {
  return (
    <BrowserRouter>
      <BrokerProvider>
        <AppShell header={{ height: 56 }} padding="md">
          <AppShell.Header>
            <Group h="100%" px="md" justify="space-between">
              <Title order={4}>Dealdesk</Title>
              <Group gap="lg">
                <QuickLog />
                <ClockBar />
                <BrokerSwitcher />
              </Group>
            </Group>
          </AppShell.Header>
          <AppShell.Main>
            <Routes>
              <Route path="/" element={<Navigate to="/deals" replace />} />
              <Route path="/deals" element={<DealsPage />} />
              <Route path="/deals/:slug" element={<DealPage />} />
              {Prototypes && (
                <Route
                  path="/prototypes/*"
                  element={
                    <Suspense>
                      <Prototypes />
                    </Suspense>
                  }
                />
              )}
              <Route path="*" element={<Text>There's no page here.</Text>} />
            </Routes>
          </AppShell.Main>
        </AppShell>
      </BrokerProvider>
    </BrowserRouter>
  );
}
