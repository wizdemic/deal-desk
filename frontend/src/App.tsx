// The app's frame: header (name, page links, quick-log, clock, broker switcher) and the pages.

import { Anchor, AppShell, Group, Text, Title } from "@mantine/core";
import { lazy, Suspense } from "react";
import { BrowserRouter, Link, Route, Routes, useMatch } from "react-router";

import { BrokerProvider, BrokerSwitcher } from "./broker";
import { CampaignsPage } from "./CampaignsPage";
import { ClockBar } from "./ClockBar";
import { DealPage } from "./DealPage";
import { DealsPage } from "./DealsPage";
import { DigestPage } from "./DigestPage";
import { QuickLog } from "./QuickLog";
import { TodayPage } from "./TodayPage";

// Stress tests and design prototypes: loaded only in dev, so the production build leaves them out.
const Prototypes = import.meta.env.DEV ? lazy(() => import("./prototypes")) : null;

export function App() {
  return (
    <BrowserRouter>
      <BrokerProvider>
        <AppShell header={{ height: 56 }} padding="md">
          <AppShell.Header>
            <Group h="100%" px="md" justify="space-between">
              <Group gap="lg">
                <Anchor component={Link} to="/" underline="never" c="inherit">
                  <Title order={4}>Dealdesk</Title>
                </Anchor>
                <HeaderLink to="/" label="Today" end />
                <HeaderLink to="/digest" label="Round-up" />
                <HeaderLink to="/deals" label="Deals" />
                <HeaderLink to="/campaigns" label="Campaigns" />
              </Group>
              <Group gap="lg">
                <QuickLog />
                <ClockBar />
                <BrokerSwitcher />
              </Group>
            </Group>
          </AppShell.Header>
          <AppShell.Main>
            <Routes>
              <Route path="/" element={<TodayPage />} />
              <Route path="/digest" element={<DigestPage />} />
              <Route path="/digest/:week" element={<DigestPage />} />
              <Route path="/deals" element={<DealsPage />} />
              <Route path="/deals/:slug" element={<DealPage />} />
              <Route path="/campaigns" element={<CampaignsPage />} />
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

/**
 * A header link, bold while you're on that page or one under it (a deal is under Deals).
 * `end`: only that exact page, for Today at "/", which every page is under.
 */
function HeaderLink({ to, label, end = false }: { to: string; label: string; end?: boolean }) {
  const active = useMatch(end ? to : `${to}/*`) !== null;
  return (
    <Anchor
      component={Link}
      to={to}
      size="sm"
      c={active ? undefined : "dimmed"}
      fw={active ? 600 : 400}
    >
      {label}
    </Anchor>
  );
}
