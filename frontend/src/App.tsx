// The app's frame: the header and the pages. The header is one row: the name and page links on
// the left; on the right Log, the one filled button, then the simulator's Demo group (clock and
// acting broker), kept apart from the broker's own work.

import { Anchor, AppShell, Badge, Box, Group, Text, Title } from "@mantine/core";
import { lazy, Suspense } from "react";
import { BrowserRouter, Link, Route, Routes, useMatch } from "react-router";

import { BrokerProvider } from "./broker";
import { CampaignsPage } from "./CampaignsPage";
import { ClockBar } from "./ClockBar";
import { DealPage } from "./DealPage";
import { DealsPage } from "./DealsPage";
import { DigestPage } from "./DigestPage";
import { QuickLog } from "./QuickLog";
import { ReviewPage, useReviewCount } from "./ReviewPage";
import { TodayPage } from "./TodayPage";

// Stress tests and design prototypes: loaded only in dev, so the production build leaves them out.
const Prototypes = import.meta.env.DEV ? lazy(() => import("./prototypes")) : null;

export function App() {
  return (
    <BrowserRouter>
      <BrokerProvider>
        <AppShell header={{ height: 56 }} padding="md">
          <AppShell.Header>
            <Group h="100%" px="md" gap="md" wrap="nowrap">
              <Anchor component={Link} to="/" underline="never" c="inherit">
                <Title order={4}>Dealdesk</Title>
              </Anchor>
              <HeaderLink to="/" label="Today" end />
              <HeaderLink to="/digest" label="Round-up" />
              <HeaderLink to="/deals" label="Deals" />
              <HeaderLink to="/campaigns" label="Campaigns" />
              <ReviewLink />
              <Box style={{ flex: 1 }} />
              <QuickLog />
              <ClockBar />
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
              <Route path="/review" element={<ReviewPage />} />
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
function HeaderLink(props: { to: string; label: string; end?: boolean; badge?: number }) {
  const { to, label, end = false, badge = 0 } = props;
  const active = useMatch(end ? to : `${to}/*`) !== null;
  return (
    <Anchor
      component={Link}
      to={to}
      size="sm"
      c={active ? undefined : "dimmed"}
      fw={active ? 600 : 400}
      style={{ whiteSpace: "nowrap" }}
    >
      {label}
      {badge > 0 && (
        <Badge size="xs" color="orange" variant="light" ml={6} style={{ verticalAlign: 1 }}>
          {badge}
        </Badge>
      )}
    </Anchor>
  );
}

/** Review, with how many items wait on the acting broker's deals; no badge when none. */
function ReviewLink() {
  const open = useReviewCount().data ?? 0;
  return <HeaderLink to="/review" label="Review" badge={open} />;
}
