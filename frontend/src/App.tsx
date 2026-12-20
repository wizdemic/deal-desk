// The app's frame: header (name, clock, broker switcher) and the pages under it.

import { AppShell, Group, Text, Title } from "@mantine/core";
import { BrowserRouter, Navigate, Route, Routes, useParams } from "react-router";

import { BrokerProvider, BrokerSwitcher, useBroker } from "./broker";
import { ClockBar } from "./ClockBar";

export function App() {
  return (
    <BrowserRouter>
      <BrokerProvider>
        <AppShell header={{ height: 56 }} padding="md">
          <AppShell.Header>
            <Group h="100%" px="md" justify="space-between">
              <Title order={4}>Dealdesk</Title>
              <Group gap="lg">
                <ClockBar />
                <BrokerSwitcher />
              </Group>
            </Group>
          </AppShell.Header>
          <AppShell.Main>
            <Routes>
              <Route path="/" element={<Navigate to="/deals" replace />} />
              <Route path="/deals" element={<DealsPlaceholder />} />
              <Route path="/deals/:slug" element={<DealPlaceholder />} />
              <Route path="*" element={<Text>There's no page here.</Text>} />
            </Routes>
          </AppShell.Main>
        </AppShell>
      </BrokerProvider>
    </BrowserRouter>
  );
}

// Stand-ins until the Deals pages are built (next files).
function DealsPlaceholder() {
  const { broker } = useBroker();
  return <Text>Deals for {broker.name} go here.</Text>;
}

function DealPlaceholder() {
  const { slug } = useParams();
  return <Text>Deal {slug} goes here.</Text>;
}
