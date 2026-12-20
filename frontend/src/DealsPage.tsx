// The Deals list: your deals, or the whole firm's, with activity so far (slice 1, step 3).

import {
  Alert,
  Anchor,
  Badge,
  Group,
  SegmentedControl,
  Table,
  Text,
  Title,
} from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";

import { api, type DealRow } from "./api";
import { useBroker } from "./broker";
import { useClock } from "./ClockBar";
import { MODELS, STAGES, count, money, simDay } from "./format";

type Scope = "mine" | "firm";

// Numbers and dates: equal-width digits so columns line up, and never split across lines.
const FIGURE = { fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" } as const;

export function DealsPage() {
  const { broker } = useBroker();
  // The scope lives in the URL (?scope=firm), so a reload or a shared link keeps it.
  const [params, setParams] = useSearchParams();
  const scope: Scope = params.get("scope") === "firm" ? "firm" : "mine";
  const deals = useQuery({
    // The broker and scope are part of the key: switching either fetches a different list.
    queryKey: ["deals", broker.id, scope],
    queryFn: () => api<DealRow[]>(`/deals?scope=${scope}`, { brokerId: broker.id }),
  });

  // Change only "scope", keeping any other setting in the URL.
  const chooseScope = (value: string) =>
    setParams((current) => {
      if (value === "firm") current.set("scope", "firm");
      else current.delete("scope");
      return current;
    });

  return (
    <>
      <Group justify="space-between" mb="md">
        <Title order={3}>Deals</Title>
        <SegmentedControl
          transitionDuration={0} // a view switch, used often: no sliding indicator
          value={scope}
          onChange={chooseScope}
          data={[
            { value: "mine", label: "My deals" },
            { value: "firm", label: "Whole firm" },
          ]}
        />
      </Group>
      {deals.isError && (
        <Alert color="red" title="Couldn't load deals">
          {deals.error.message}
        </Alert>
      )}
      {deals.data?.length === 0 &&
        (scope === "mine" ? (
          // Their own list is empty, but colleagues may have deals: offer the way there.
          <Text c="dimmed">
            You don't own any deals yet.{" "}
            <Anchor component="button" onClick={() => chooseScope("firm")}>
              See the whole firm's deals
            </Anchor>
          </Text>
        ) : (
          <Text c="dimmed">No deals yet.</Text>
        ))}
      {deals.data && deals.data.length > 0 && (
        <DealsTable deals={deals.data} showOwner={scope === "firm"} />
      )}
    </>
  );
}

function DealsTable({ deals, showOwner }: { deals: DealRow[]; showOwner: boolean }) {
  const now = useClock().data?.sim_now; // dates outside the sim's year show their year
  return (
    // Narrower than this, the table scrolls sideways in its own box, not the whole page.
    <Table.ScrollContainer minWidth={800}>
      <Table striped highlightOnHover>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Deal</Table.Th>
            {showOwner && <Table.Th>Owner</Table.Th>}
            <Table.Th>Model</Table.Th>
            <Table.Th>Stage</Table.Th>
            <Table.Th ta="right">Asking</Table.Th>
            <Table.Th ta="right">NDAs</Table.Th>
            <Table.Th ta="right">Offers</Table.Th>
            <Table.Th ta="right">Passes</Table.Th>
            <Table.Th>Last activity</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {deals.map((deal) => (
            <Table.Tr key={deal.id}>
              <Table.Td>
                {/* At most two lines; the full name is in the tooltip and on the deal page. */}
                <Anchor
                  component={Link}
                  to={`/deals/${deal.slug}`}
                  lineClamp={2}
                  title={deal.name}
                >
                  {deal.name}
                </Anchor>
              </Table.Td>
              {showOwner && <Table.Td>{deal.owner.name}</Table.Td>}
              <Table.Td style={{ whiteSpace: "nowrap" }}>
                {MODELS[deal.business_model] ?? deal.business_model}
              </Table.Td>
              <Table.Td>
                <StageBadge stage={deal.stage} />
              </Table.Td>
              <Table.Td ta="right" style={FIGURE}>
                {money(deal.asking_price)}
              </Table.Td>
              <Table.Td ta="right" style={FIGURE}>
                {count(deal.ndas)}
              </Table.Td>
              <Table.Td ta="right" style={FIGURE}>
                {count(deal.offers)}
              </Table.Td>
              <Table.Td ta="right" style={FIGURE}>
                {count(deal.passes)}
              </Table.Td>
              <Table.Td style={FIGURE}>
                {deal.last_activity_at ? simDay(deal.last_activity_at, now) : "–"}
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

export function StageBadge({ stage }: { stage: string }) {
  const { label, color } = STAGES[stage] ?? { label: stage, color: "gray" };
  return (
    <Badge color={color} variant="light">
      {label}
    </Badge>
  );
}
