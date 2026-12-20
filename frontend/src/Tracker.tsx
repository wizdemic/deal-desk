// F1 campaign tracker on the deal page: did a marketing change bring good buyers forward?
// Every number comes from GET /deals/{slug}/tracker; the server computes it (funnel rules vN).

import { BarChart } from "@mantine/charts";
import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  Group,
  Radio,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Textarea,
  Title,
} from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";

import {
  api,
  type Campaign,
  type Conclusion,
  type ConclusionInput,
  type Confounders,
  type CopyVersion,
  type Funnel,
  type FunnelStage,
  type NdaWeek,
  type Tracker as TrackerData,
} from "./api";
import { useClock } from "./ClockBar";
import { NewCampaign } from "./NewCampaign";
import { CAMPAIGN_TYPES, CONCLUSIONS, METRICS, PASS_REASONS, percent, simDay } from "./format";

const MIN_N = 15; // mirrors MIN_N in backend/dealdesk/tracker/funnel.py, for the wording only
const VERSION_COLORS = ["gray.5", "blue.6", "teal.6", "violet.6"]; // oldest first, then repeat
const BEFORE_ANY_COPY = "Before any copy";
const WEEK_KEY = "Sim week"; // the chart's x-axis key in each data row

export function Tracker({ slug }: { slug: string }) {
  const tracker = useQuery({
    queryKey: ["tracker", slug],
    queryFn: () => api<TrackerData>(`/deals/${slug}/tracker`),
  });
  const now = useClock().data?.sim_now;
  if (tracker.isError) {
    return (
      <Alert color="red" title="Couldn't load the campaign tracker">
        {tracker.error.message}
      </Alert>
    );
  }
  if (!tracker.data) return null;
  const data = tracker.data;
  const empty = data.copy_versions.length === 0 && data.campaigns.length === 0;

  return (
    <Stack>
      <Group justify="space-between" align="baseline">
        <Group gap="sm" align="baseline">
          <Title order={3}>Campaign tracker</Title>
          <Text size="xs" c="dimmed" title="Which version of the funnel definitions produced this">
            funnel rules v{data.funnel_version}
          </Text>
        </Group>
        <NewCampaign slug={slug} copyVersions={data.copy_versions.length} />
      </Group>
      {empty && <Text c="dimmed">No campaigns on this deal yet.</Text>}
      {data.copy_versions.length > 0 && (
        <Card withBorder>
          <ListingCopy data={data} slug={slug} now={now} />
        </Card>
      )}
      {data.campaigns.length > 0 && (
        <Card withBorder>
          <Title order={4} mb="sm">
            Other campaigns
          </Title>
          <Stack gap="xl">
            {data.campaigns.map(({ campaign, funnel }) => (
              <OtherCampaign
                key={campaign.id}
                campaign={campaign}
                funnel={funnel}
                slug={slug}
                now={now}
              />
            ))}
          </Stack>
        </Card>
      )}
      {data.attribution.length > 0 && (
        <Card withBorder>
          <Attribution rows={data.attribution} now={now} />
        </Card>
      )}
    </Stack>
  );
}

// --- listing copy: chart, funnel per version, hypotheses -----------------------------------------

function ListingCopy({ data, slug, now }: { data: TrackerData; slug: string; now?: string }) {
  const versions = data.copy_versions;
  return (
    <>
      <Title order={4}>Listing copy</Title>
      <Text size="sm" c="dimmed" mb="sm">
        Each NDA counts for the copy that was live when it was signed, and that buyer's later steps
        follow it.
      </Text>
      <NdaChart weeks={data.ndas_by_week} versions={versions} />
      {data.unattributed_ndas > 0 && (
        <Text size="xs" c="orange" mt={4}>
          {data.unattributed_ndas} NDA(s) were signed while no copy was live; they're left out of
          the funnels.
        </Text>
      )}
      <CopyTable versions={versions} now={now} />
      {versions.slice(1).map((version, i) => (
        <Hypothesis
          key={version.campaign.id}
          campaign={version.campaign}
          slug={slug}
          verdict={<VerdictLine version={version} previous={versions[i]} />}
        />
      ))}
    </>
  );
}

function NdaChart({ weeks, versions }: { weeks: NdaWeek[]; versions: CopyVersion[] }) {
  if (weeks.length === 0) return null;
  const names = new Map(versions.map((v) => [v.campaign.id, v.campaign.name]));
  const series = versions.map((v, i) => ({
    name: v.campaign.name,
    color: VERSION_COLORS[i % VERSION_COLORS.length],
  }));
  if (weeks.some((w) => w.ndas.some((n) => n.campaign_id === null))) {
    series.unshift({ name: BEFORE_ANY_COPY, color: "orange.5" });
  }
  // One row per week: { "Sim week": "W3", "Listing v1": 2, "Listing v2": 0 }, zeros filled in.
  const rows = weeks.map((w) => {
    const counts: Record<string, number> = Object.fromEntries(series.map((s) => [s.name, 0]));
    for (const n of w.ndas) {
      const name = n.campaign_id === null ? BEFORE_ANY_COPY : (names.get(n.campaign_id) ?? "?");
      counts[name] += n.count;
    }
    return { [WEEK_KEY]: weekLabel(w.week), ...counts };
  });
  // A dashed line where each later version went live.
  const switches = versions.slice(1).flatMap((v) => {
    const week = weekContaining(weeks, v.campaign.started_at);
    if (week === null) return [];
    return [{ x: weekLabel(week), label: `${v.campaign.name} live`, color: "dark.3" }];
  });

  return (
    <>
      <BarChart
        h={180}
        data={rows}
        dataKey={WEEK_KEY}
        type="stacked"
        series={series}
        withLegend
        referenceLines={switches}
        yAxisProps={{ allowDecimals: false }}
        barProps={{ isAnimationActive: false }} // data, seen often: no grow-in animation
      />
      <Text size="xs" c="dimmed">
        NDAs signed per sim week. W0 and W-1 are history from before the simulation started.
      </Text>
    </>
  );
}

function CopyTable({ versions, now }: { versions: CopyVersion[]; now?: string }) {
  // The hypothesis metric of each later version is bold in its own column.
  const tested = (v: CopyVersion, metric: string) => v.vs_previous?.metric === metric;
  return (
    <Table.ScrollContainer minWidth={520} mt="md">
      <Table verticalSpacing={6} withColumnBorders>
        <Table.Thead>
          <Table.Tr>
            <Table.Th />
            {versions.map((v) => (
              <Table.Th key={v.campaign.id}>
                <VersionHeader version={v} now={now} />
              </Table.Th>
            ))}
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          <Table.Tr>
            <Table.Td>
              <Text size="sm">NDAs (n)</Text>
            </Table.Td>
            {versions.map((v) => (
              <Table.Td key={v.campaign.id}>
                <Text size="sm" style={{ fontVariantNumeric: "tabular-nums" }}>
                  {v.funnel.n}
                </Text>
                <Text size="xs" c="dimmed">
                  {v.ndas_per_week.toFixed(1)} per week
                </Text>
              </Table.Td>
            ))}
          </Table.Tr>
          {versions[0].funnel.stages.map(({ metric }) => (
            <Table.Tr key={metric}>
              <Table.Td>
                <Text size="sm">{METRICS[metric]}</Text>
              </Table.Td>
              {versions.map((v) => (
                <Table.Td key={v.campaign.id}>
                  <StageCell stage={stageOf(v.funnel, metric)} bold={tested(v, metric)} />
                </Table.Td>
              ))}
            </Table.Tr>
          ))}
          <Table.Tr>
            <Table.Td>
              <Text size="sm">Pass reasons</Text>
            </Table.Td>
            {versions.map((v) => (
              <Table.Td key={v.campaign.id}>
                <Text size="xs">{passReasons(v.funnel)}</Text>
              </Table.Td>
            ))}
          </Table.Tr>
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

function VersionHeader({ version, now }: { version: CopyVersion; now?: string }) {
  const { campaign } = version;
  return (
    <Stack gap={2}>
      <Group gap={6}>
        <Text size="sm" fw={600}>
          {campaign.name}
        </Text>
        {campaign.ended_at === null && (
          <Badge size="xs" color="green" variant="light">
            live
          </Badge>
        )}
        {version.too_short && (
          <Badge size="xs" color="orange" variant="light">
            too short to judge
          </Badge>
        )}
      </Group>
      <Text size="xs" c="dimmed" fw={400}>
        {simDay(campaign.started_at, now)} –{" "}
        {campaign.ended_at ? simDay(campaign.ended_at, now) : "now"} · {liveFor(version.live_days)}
      </Text>
      {campaign.headline && (
        <Text size="xs" fs="italic" fw={400}>
          “{campaign.headline}”
        </Text>
      )}
    </Stack>
  );
}

function VerdictLine({ version, previous }: { version: CopyVersion; previous: CopyVersion }) {
  const vs = version.vs_previous;
  if (vs === null) return null;
  const metric = METRICS[vs.metric].toLowerCase();
  const [before, after] = [previous.campaign.name, version.campaign.name];
  let text: string;
  let color = "dimmed";
  switch (vs.verdict) {
    case "too_short":
      text = "Too short to judge: each version needs at least 3 days live.";
      color = "orange";
      break;
    case "not_a_rate":
      text =
        `This hypothesis is about NDAs, so compare NDAs per week: ${before} ` +
        `${previous.ndas_per_week.toFixed(1)}, ${after} ${version.ndas_per_week.toFixed(1)}. ` +
        "There's no interval for this.";
      break;
    case "not_enough_evidence":
      text =
        Math.min(previous.funnel.n, version.funnel.n) < MIN_N
          ? `Not enough evidence yet: ${before} has ${previous.funnel.n} NDAs and ${after} ` +
            `${version.funnel.n}; each needs at least ${MIN_N}.`
          : `Not enough evidence yet: the 95% intervals for ${metric} overlap.`;
      break;
    case "clearly_higher":
    case "clearly_lower":
      text =
        `${capitalise(metric)} is clearly ${vs.verdict === "clearly_higher" ? "higher" : "lower"}` +
        ` than under ${before}, ` +
        (vs.as_expected ? "as the hypothesis expected." : "against the hypothesis.");
      color = vs.as_expected ? "green" : "red";
      break;
  }
  return (
    <Text size="sm" c={color}>
      {text}
    </Text>
  );
}

// --- other campaigns --------------------------------------------------------------------------

function OtherCampaign(props: { campaign: Campaign; funnel: Funnel; slug: string; now?: string }) {
  const { campaign, funnel, slug, now } = props;
  return (
    <div>
      <Group gap={6}>
        <Text fw={600}>{campaign.name}</Text>
        <Badge size="xs" variant="light">
          {CAMPAIGN_TYPES[campaign.type]}
        </Badge>
      </Group>
      <Text size="xs" c="dimmed">
        {simDay(campaign.started_at, now)}
        {campaign.segment && ` · to ${campaign.segment}`} · camp:{campaign.handle}
      </Text>
      <SimpleGrid cols={{ base: 2, sm: 5 }} mt="xs">
        <div>
          <Text size="xs" c="dimmed">
            Buyers reached (n)
          </Text>
          <Text size="sm" style={{ fontVariantNumeric: "tabular-nums" }}>
            {funnel.n}
          </Text>
        </div>
        {funnel.stages.map((stage) => (
          <div key={stage.metric}>
            <Text size="xs" c="dimmed">
              {METRICS[stage.metric]}
            </Text>
            <StageCell stage={stage} bold={stage.metric === campaign.expected_metric} />
          </div>
        ))}
      </SimpleGrid>
      <Hypothesis campaign={campaign} slug={slug} />
    </div>
  );
}

// --- hypothesis and conclusion ------------------------------------------------------------------

function Hypothesis(props: { campaign: Campaign; slug: string; verdict?: ReactNode }) {
  const { campaign, slug, verdict } = props;
  const direction = campaign.expected_direction === "increase" ? "rise" : "fall";
  return (
    <Stack gap={6} mt="md">
      <Text size="sm">
        <Text span fw={600}>
          {campaign.name} hypothesis:
        </Text>{" "}
        {campaign.hypothesis}{" "}
        <Text span size="xs" c="dimmed">
          (expects {METRICS[campaign.expected_metric].toLowerCase()} to {direction})
        </Text>
      </Text>
      {verdict}
      <ConclusionBox campaign={campaign} slug={slug} />
    </Stack>
  );
}

const CONFOUNDERS: Record<keyof Confounders, string> = {
  price_changed: "The asking price changed during the test",
  seasonal: "Seasonal effect (holidays, year end)",
  overlapping_campaign: "Another campaign ran at the same time",
};

function ConclusionBox({ campaign, slug }: { campaign: Campaign; slug: string }) {
  const [editing, setEditing] = useState(campaign.conclusion === null);
  if (editing || campaign.conclusion === null) {
    return <ConclusionForm campaign={campaign} slug={slug} onDone={() => setEditing(false)} />;
  }
  const { label, color } = CONCLUSIONS[campaign.conclusion];
  const ticked = (Object.keys(CONFOUNDERS) as (keyof Confounders)[]).filter(
    (key) => campaign.confounders[key],
  );
  return (
    <Group gap="xs" align="baseline">
      <Badge color={color} variant="light">
        {label}
      </Badge>
      {campaign.conclusion_note && <Text size="sm">{campaign.conclusion_note}</Text>}
      {ticked.length > 0 && (
        <Text size="xs" c="dimmed">
          Caveats: {ticked.map((key) => CONFOUNDERS[key].toLowerCase()).join("; ")}
        </Text>
      )}
      <Button variant="subtle" size="compact-xs" onClick={() => setEditing(true)}>
        Revise
      </Button>
    </Group>
  );
}

function ConclusionForm(props: { campaign: Campaign; slug: string; onDone: () => void }) {
  const { campaign, slug, onDone } = props;
  const queryClient = useQueryClient();
  const [conclusion, setConclusion] = useState<Conclusion | null>(campaign.conclusion);
  const [note, setNote] = useState(campaign.conclusion_note ?? "");
  const [confounders, setConfounders] = useState<Confounders>(campaign.confounders);
  const save = useMutation({
    mutationFn: (body: ConclusionInput) =>
      api<Campaign>(`/campaigns/${campaign.id}/conclusion`, { method: "PUT", body }),
    onSuccess: async () => {
      // The tracker and the campaigns list both show the status: refresh both.
      await queryClient.invalidateQueries({ queryKey: ["tracker", slug] });
      await queryClient.invalidateQueries({ queryKey: ["campaigns"] });
      onDone();
    },
  });

  return (
    <Stack gap={6} p="sm" bg="gray.0" style={{ borderRadius: "var(--mantine-radius-sm)" }}>
      <Text size="sm" fw={600}>
        Close the hypothesis
      </Text>
      <Text size="xs" c="dimmed">
        First, tick anything else that could explain the result:
      </Text>
      {(Object.entries(CONFOUNDERS) as [keyof Confounders, string][]).map(([key, label]) => (
        <Checkbox
          key={key}
          size="xs"
          label={label}
          checked={confounders[key]}
          onChange={(event) =>
            setConfounders({ ...confounders, [key]: event.currentTarget.checked })
          }
        />
      ))}
      <Radio.Group value={conclusion} onChange={(value) => setConclusion(value as Conclusion)}>
        <Group gap="md" mt={4}>
          {(Object.keys(CONCLUSIONS) as Conclusion[]).map((value) => (
            <Radio key={value} size="xs" value={value} label={CONCLUSIONS[value].label} />
          ))}
        </Group>
      </Radio.Group>
      <Textarea
        size="xs"
        placeholder="What you concluded, and why (optional)"
        autosize
        minRows={2}
        maxLength={2000}
        value={note}
        onChange={(event) => setNote(event.currentTarget.value)}
      />
      {save.isError && (
        <Text size="xs" c="red">
          {save.error.message}
        </Text>
      )}
      <Group gap="xs">
        <Button
          size="xs"
          disabled={conclusion === null || save.isPending}
          onClick={() =>
            conclusion && save.mutate({ conclusion, note: note.trim() || undefined, confounders })
          }
        >
          Save conclusion
        </Button>
        {campaign.conclusion !== null && (
          <Button size="xs" variant="subtle" onClick={onDone}>
            Cancel
          </Button>
        )}
      </Group>
    </Stack>
  );
}

// --- attribution ------------------------------------------------------------------------------

function Attribution({ rows, now }: { rows: TrackerData["attribution"]; now?: string }) {
  return (
    <>
      <Title order={4}>Attribution</Title>
      <Text size="sm" c="dimmed" mb="sm">
        Attribution is indicative; buyers often see several touches.
      </Text>
      <Table.ScrollContainer minWidth={420}>
        <Table verticalSpacing={4}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Buyer</Table.Th>
              <Table.Th>First touch</Table.Th>
              <Table.Th>Last touch</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rows.map(({ buyer, first, last }) => (
              <Table.Tr key={buyer.id}>
                <Table.Td>{buyer.name}</Table.Td>
                <Table.Td>
                  {first.campaign_name} · {simDay(first.at, now)}
                </Table.Td>
                <Table.Td>
                  {last.campaign_name} · {simDay(last.at, now)}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </>
  );
}

// --- small pieces -------------------------------------------------------------------------------

function StageCell({ stage, bold }: { stage: FunnelStage; bold: boolean }) {
  if (stage.rate === null || stage.low === null || stage.high === null) {
    return <Text size="sm">–</Text>;
  }
  return (
    <>
      <Text size="sm" fw={bold ? 700 : 400} style={{ fontVariantNumeric: "tabular-nums" }}>
        {percent(stage.rate)} ({stage.count})
      </Text>
      <Text size="xs" c="dimmed" style={{ fontVariantNumeric: "tabular-nums" }}>
        95%: {percent(stage.low)}–{percent(stage.high)}
      </Text>
    </>
  );
}

function stageOf(funnel: Funnel, metric: string): FunnelStage {
  // Every funnel of one kind has the same stages; a miss would be an API change.
  const stage = funnel.stages.find((s) => s.metric === metric);
  return stage ?? { metric: "offer", count: 0, rate: null, low: null, high: null };
}

function passReasons(funnel: Funnel): string {
  if (funnel.pass_reasons.length === 0) return "–";
  return funnel.pass_reasons
    .slice(0, 3)
    .map(({ reason, count }) => `${PASS_REASONS[reason] ?? reason} ${count}`)
    .join(", ");
}

function weekLabel(week: number): string {
  return `W${week}`;
}

/** The chart week a moment falls in, or null if it's after the last week shown. */
function weekContaining(weeks: NdaWeek[], moment: string): number | null {
  const at = Date.parse(moment);
  const lastEnds = Date.parse(weeks[weeks.length - 1].starts_at) + 7 * 24 * 3600 * 1000;
  if (at >= lastEnds) return null;
  let found: number | null = null;
  for (const w of weeks) if (Date.parse(w.starts_at) <= at) found = w.week; // weeks are in order
  return found;
}

function liveFor(days: number): string {
  if (days < 1) return "under a day";
  const whole = Math.round(days);
  return whole === 1 ? "1 day" : `${whole} days`;
}

function capitalise(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}
