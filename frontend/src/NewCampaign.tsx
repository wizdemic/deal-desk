// Starting a campaign or a new listing copy version, with the hypothesis it tests (SPEC F1).
// The server checks everything again; this form only keeps the obvious mistakes out.

import {
  Button,
  Modal,
  MultiSelect,
  SegmentedControl,
  Select,
  Stack,
  Text,
  TextInput,
  Textarea,
} from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  api,
  type BuyerOption,
  type Campaign,
  type CampaignInput,
  type CampaignType,
  type ExpectedDirection,
  type FunnelMetric,
} from "./api";
import { useBroker } from "./broker";
import { CAMPAIGN_TYPES, METRICS } from "./format";

// What each type usually aims to move, picked when the type changes; the broker can change it.
const USUAL_METRIC: Record<CampaignType, FunnelMetric> = {
  listing_copy: "buyer_initiated_contact",
  email_blast: "nda_signed",
  external_post: "nda_signed",
  direct_outreach: "buyer_initiated_contact",
};

const EXAMPLE_HYPOTHESIS =
  "Leading with 92% recurring revenue will lift buyer-initiated contacts from SaaS operators.";

export function NewCampaign({ slug, copyVersions }: { slug: string; copyVersions: number }) {
  const [opened, setOpened] = useState(false);
  return (
    <>
      <Button size="xs" variant="light" onClick={() => setOpened(true)}>
        New campaign
      </Button>
      <Modal
        opened={opened}
        onClose={() => setOpened(false)}
        title="New campaign"
        size="lg"
        transitionProps={{ duration: 0 }} // like the quick-log: no open/close animation
      >
        {/* Mounted only while open, so every opening starts with a fresh form. */}
        {opened && (
          <CampaignForm slug={slug} copyVersions={copyVersions} onDone={() => setOpened(false)} />
        )}
      </Modal>
    </>
  );
}

function CampaignForm(props: { slug: string; copyVersions: number; onDone: () => void }) {
  const { slug, copyVersions, onDone } = props;
  const { broker } = useBroker();
  const queryClient = useQueryClient();
  const [type, setType] = useState<CampaignType>("listing_copy");
  const [name, setName] = useState(`Listing v${copyVersions + 1}`);
  const [hypothesis, setHypothesis] = useState("");
  const [metric, setMetric] = useState<FunnelMetric>(USUAL_METRIC.listing_copy);
  const [direction, setDirection] = useState<ExpectedDirection>("increase");
  const [headline, setHeadline] = useState("");
  const [teaser, setTeaser] = useState("");
  const [description, setDescription] = useState("");
  const [segment, setSegment] = useState("");
  const [recipients, setRecipients] = useState<string[]>([]);

  const isCopy = type === "listing_copy";
  const takesRecipients = type === "email_blast" || type === "direct_outreach";
  const buyers = useQuery({
    queryKey: ["buyers"],
    queryFn: () => api<BuyerOption[]>("/buyers"),
    enabled: takesRecipients, // only fetched when the picker is shown
  });

  const create = useMutation({
    mutationFn: (body: CampaignInput) =>
      api<Campaign>(`/deals/${slug}/campaigns`, { method: "POST", body, brokerId: broker.id }),
    onSuccess: async () => {
      // The tracker, the campaigns list and the deal page's listing copy all change.
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["tracker", slug] }),
        queryClient.invalidateQueries({ queryKey: ["campaigns"] }),
        queryClient.invalidateQueries({ queryKey: ["deal", slug] }),
      ]);
      onDone();
    },
  });

  function chooseType(value: CampaignType) {
    setType(value);
    setMetric(USUAL_METRIC[value]);
    // Suggest the next version's name, but only over a name we suggested ourselves.
    const suggested = `Listing v${copyVersions + 1}`;
    if (value === "listing_copy" && name === "") setName(suggested);
    if (value !== "listing_copy" && name === suggested) setName("");
  }

  const missing = [
    !name.trim() && "a name",
    !hypothesis.trim() && "a hypothesis",
    isCopy && !headline.trim() && "a headline",
    type === "email_blast" && !segment.trim() && "a segment",
  ].filter(Boolean);

  function submit() {
    create.mutate({
      type,
      name: name.trim(),
      hypothesis: hypothesis.trim(),
      expected_metric: metric,
      expected_direction: direction,
      copy: isCopy
        ? {
            headline: headline.trim(),
            teaser: teaser.trim() || undefined,
            description: description.trim() || undefined,
          }
        : undefined,
      segment: type === "email_blast" ? segment.trim() : undefined,
      recipient_buyer_ids: takesRecipients ? recipients.map(Number) : undefined,
    });
  }

  return (
    <Stack gap="sm">
      <Select
        label="Type"
        data={(Object.keys(CAMPAIGN_TYPES) as CampaignType[]).map((value) => ({
          value,
          label: value === "listing_copy" ? "New listing copy version" : CAMPAIGN_TYPES[value],
        }))}
        value={type}
        onChange={(value) => value && chooseType(value as CampaignType)}
        allowDeselect={false}
      />
      {isCopy && (
        <Text size="xs" c="dimmed">
          The live copy version ends now, and NDAs from now on count for this one.
        </Text>
      )}
      <TextInput
        label="Name"
        description="Quick-log refers to it by this name, e.g. camp:listing-v2"
        value={name}
        onChange={(event) => setName(event.currentTarget.value)}
        maxLength={200}
        required
      />
      <Textarea
        label="Hypothesis"
        description="What you expect to change, for whom, and why"
        placeholder={EXAMPLE_HYPOTHESIS}
        value={hypothesis}
        onChange={(event) => setHypothesis(event.currentTarget.value)}
        autosize
        minRows={2}
        maxLength={2000}
        required
      />
      <Select
        label="Expected metric"
        data={(Object.keys(METRICS) as FunnelMetric[]).map((value) => ({
          value,
          label: METRICS[value],
        }))}
        value={metric}
        onChange={(value) => value && setMetric(value as FunnelMetric)}
        allowDeselect={false}
      />
      <div>
        <Text size="sm" fw={500} mb={4}>
          Expected direction
        </Text>
        <SegmentedControl
          transitionDuration={0}
          value={direction}
          onChange={(value) => setDirection(value as ExpectedDirection)}
          data={[
            { value: "increase", label: "Increase" },
            { value: "decrease", label: "Decrease" },
          ]}
        />
      </div>

      {isCopy && (
        <>
          <TextInput
            label="Headline"
            value={headline}
            onChange={(event) => setHeadline(event.currentTarget.value)}
            maxLength={200}
            required
          />
          <TextInput
            label="Teaser"
            value={teaser}
            onChange={(event) => setTeaser(event.currentTarget.value)}
            maxLength={500}
          />
          <Textarea
            label="Description"
            value={description}
            onChange={(event) => setDescription(event.currentTarget.value)}
            autosize
            minRows={3}
            maxLength={5000}
          />
        </>
      )}
      {type === "email_blast" && (
        <TextInput
          label="Segment"
          description="Who it goes to"
          placeholder="Buyers active on other SaaS deals"
          value={segment}
          onChange={(event) => setSegment(event.currentTarget.value)}
          maxLength={500}
          required
        />
      )}
      {takesRecipients && (
        <MultiSelect
          label="Recipients"
          description="Each gets a 'sent' touch; they're this campaign's n"
          placeholder={buyers.isPending ? "Loading buyers…" : "Search buyers"}
          data={(buyers.data ?? []).map((b) => ({
            value: String(b.id),
            label: b.company ? `${b.name} (${b.company})` : b.name,
          }))}
          value={recipients}
          onChange={setRecipients}
          searchable
          hidePickedOptions
          nothingFoundMessage="No buyer by that name"
          error={buyers.isError ? buyers.error.message : undefined}
        />
      )}

      {create.isError && (
        <Text size="sm" c="red">
          {create.error.message}
        </Text>
      )}
      <Button onClick={submit} disabled={missing.length > 0 || create.isPending}>
        {isCopy ? "Start this copy version" : "Start campaign"}
      </Button>
      {missing.length > 0 && (
        <Text size="xs" c="dimmed">
          Still needs {missing.join(", ")}.
        </Text>
      )}
    </Stack>
  );
}
