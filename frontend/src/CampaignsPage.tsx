// Every campaign on your deals (or the firm's): which hypotheses still need a conclusion (F1).

import {
  Alert,
  Anchor,
  Badge,
  Checkbox,
  Group,
  SegmentedControl,
  Table,
  Text,
  Title,
} from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { api, type CampaignRow } from "./api";
import { useBroker } from "./broker";
import { useClock } from "./ClockBar";
import { CAMPAIGN_TYPES, CONCLUSIONS, simDay } from "./format";

type Scope = "mine" | "firm";

export function CampaignsPage() {
  const { broker } = useBroker();
  const [params, setParams] = useSearchParams();
  const scope: Scope = params.get("scope") === "firm" ? "firm" : "mine";
  // Every deal starts with a baseline copy version; hidden by default so the list isn't 40
  // rows of "Listing v1" with nothing to decide.
  const [showBaselines, setShowBaselines] = useState(false);
  const campaigns = useQuery({
    queryKey: ["campaigns", broker.id, scope],
    queryFn: () => api<CampaignRow[]>(`/campaigns?scope=${scope}`, { brokerId: broker.id }),
  });

  // Change only "scope", keeping any other setting in the URL (as on the Deals page).
  const chooseScope = (value: string) =>
    setParams((current) => {
      if (value === "firm") current.set("scope", "firm");
      else current.delete("scope");
      return current;
    });

  const rows = campaigns.data ?? [];
  const baselines = rows.filter((r) => r.status === "baseline").length;
  const open = rows.filter((r) => r.status === "open").length;
  const shown = showBaselines ? rows : rows.filter((r) => r.status !== "baseline");

  return (
    <>
      <Group justify="space-between" mb="xs">
        <Title order={3}>Campaigns</Title>
        <SegmentedControl
          transitionDuration={0}
          value={scope}
          onChange={chooseScope}
          data={[
            { value: "mine", label: "My campaigns" },
            { value: "firm", label: "Whole firm" },
          ]}
        />
      </Group>
      {campaigns.isError && (
        <Alert color="red" title="Couldn't load campaigns">
          {campaigns.error.message}
        </Alert>
      )}
      {campaigns.data && (
        <Group justify="space-between" mb="md">
          <Text size="sm" c={open > 0 ? undefined : "dimmed"}>
            {open === 0
              ? "No hypotheses waiting for a conclusion."
              : `${open} ${open === 1 ? "hypothesis is" : "hypotheses are"} waiting ` +
                "for a conclusion."}
          </Text>
          {baselines > 0 && (
            <Checkbox
              size="xs"
              label={`Show baseline copy versions (${baselines})`}
              checked={showBaselines}
              onChange={(event) => setShowBaselines(event.currentTarget.checked)}
            />
          )}
        </Group>
      )}
      {campaigns.data && shown.length === 0 && (
        <Text c="dimmed">
          No campaigns {baselines > 0 ? "besides the baseline listing copy " : ""}yet. Start one
          from a deal's campaign tracker.
        </Text>
      )}
      {shown.length > 0 && <CampaignsTable rows={shown} showOwner={scope === "firm"} />}
    </>
  );
}

function CampaignsTable({ rows, showOwner }: { rows: CampaignRow[]; showOwner: boolean }) {
  const now = useClock().data?.sim_now;
  return (
    <Table.ScrollContainer minWidth={800}>
      <Table striped highlightOnHover verticalSpacing={6}>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Status</Table.Th>
            <Table.Th>Campaign</Table.Th>
            <Table.Th>Deal</Table.Th>
            {showOwner && <Table.Th>Owner</Table.Th>}
            <Table.Th>Hypothesis</Table.Th>
            <Table.Th>Started</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rows.map((row) => (
            <Table.Tr key={row.id}>
              <Table.Td>
                <StatusBadge row={row} />
              </Table.Td>
              <Table.Td>
                <Text size="sm">{row.name}</Text>
                <Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>
                  {CAMPAIGN_TYPES[row.type]}
                </Text>
              </Table.Td>
              <Table.Td>
                {/* The deal page holds the tracker, where the hypothesis is concluded. */}
                <Anchor component={Link} to={`/deals/${row.deal_slug}`} size="sm" lineClamp={2}>
                  {row.deal_name}
                </Anchor>
              </Table.Td>
              {showOwner && (
                <Table.Td>
                  <Text size="sm">{row.owner.name}</Text>
                </Table.Td>
              )}
              <Table.Td>
                <Text size="sm" lineClamp={2} title={row.hypothesis}>
                  {row.hypothesis}
                </Text>
              </Table.Td>
              <Table.Td style={{ whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" }}>
                <Text size="sm">{simDay(row.started_at, now)}</Text>
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

function StatusBadge({ row }: { row: CampaignRow }) {
  if (row.conclusion !== null) {
    const { label, color } = CONCLUSIONS[row.conclusion];
    return (
      <Badge color={color} variant="light">
        {label}
      </Badge>
    );
  }
  return row.status === "open" ? (
    <Badge color="blue" variant="light">
      Open
    </Badge>
  ) : (
    <Badge color="gray" variant="light">
      Baseline
    </Badge>
  );
}
