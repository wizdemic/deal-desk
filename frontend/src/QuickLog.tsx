// Logging what happened (SPEC F0.3): press L anywhere, or click Log, and fill in a short form.
// Buyer, deal, what happened, a note; nothing to learn. Only the fields a type needs appear
// (an amount for an offer, a reason for a pass), and direction and channel start at the type's
// usual value. The server checks everything again and says what's missing.

import {
  Alert,
  Anchor,
  Button,
  Combobox,
  Group,
  InputBase,
  Kbd,
  Modal,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
  useCombobox,
} from "@mantine/core";
import { useHotkeys } from "@mantine/hooks";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  api,
  type BuyerOption,
  type CampaignRow,
  type Channel,
  type DealRow,
  type LogInput,
  type LogSaved,
  type LogType,
} from "./api";
import { useBroker } from "./broker";
import { CHANNELS, LOG_TYPES, money, PASS_REASONS } from "./format";

/** Types the broker usually starts (so "to buyer" by default); for the rest the buyer did. */
const TWO_WAY: LogType[] = ["call", "message", "meeting"];
const NEEDS_BOTH: LogType[] = ["nda_signed", "offer", "pass"];
export function QuickLog() {
  const [opened, setOpened] = useState(false);
  useHotkeys([["l", () => setOpened(true)]]); // ignored while typing in an input
  return (
    <>
      {/* The one filled button in the header: logging is the broker's main way in. */}
      <Button size="xs" onClick={() => setOpened(true)} style={{ flexShrink: 0 }}>
        Log <Kbd ml={6} size="xs">L</Kbd>
      </Button>
      <Modal
        opened={opened}
        onClose={() => setOpened(false)}
        title="Log what happened"
        size="xl"
      >
        {/* Mounted only while open, so every opening starts from a clean slate. */}
        {opened && <LogForm onSaved={() => setOpened(false)} />}
      </Modal>
    </>
  );
}

type BuyerChoice = { id: number; name: string } | { id: null; name: string } | null; // null id: new

function LogForm({ onSaved }: { onSaved: () => void }) {
  const { broker } = useBroker();
  const queryClient = useQueryClient();
  const [buyer, setBuyer] = useState<BuyerChoice>(null);
  const [deal, setDeal] = useState<string | null>(null);
  const [type, setType] = useState<LogType>("note");
  const [outbound, setOutbound] = useState(true); // only asked for two-way types
  const [amountText, setAmountText] = useState(""); // as typed: "250k"
  const [reason, setReason] = useState<string | null>(null);
  const [topic, setTopic] = useState("");
  const [more, setMore] = useState(false);
  const [channel, setChannel] = useState<Channel | null>(null); // null: the type's default
  const [campaign, setCampaign] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [tried, setTried] = useState(false); // a save was tried: now say what's missing loudly

  const deals = useQuery({
    queryKey: ["deals", broker.id, "firm"], // the Deals page's key: they share the list
    queryFn: () => api<DealRow[]>("/deals?scope=firm", { brokerId: broker.id }),
  });
  const campaigns = useQuery({
    queryKey: ["campaigns", broker.id, "firm"],
    queryFn: () => api<CampaignRow[]>("/campaigns?scope=firm", { brokerId: broker.id }),
    enabled: more && deal !== null, // only once someone looks for it
  });

  const amount = parseAmount(amountText);
  const body: LogInput = {
    type,
    ...(buyer && (buyer.id !== null ? { buyer_id: buyer.id } : { new_buyer: buyer.name })),
    ...(deal && { deal }),
    ...(TWO_WAY.includes(type) && { direction: outbound ? "outbound" : "inbound" }),
    ...(type !== "note" && channel && { channel }),
    ...(type === "diligence_question" && { topic: topic.trim() }),
    ...(type === "offer" && amount !== null && { amount }),
    ...(type === "pass" && reason && { pass_reason: reason }),
    ...(campaign && { campaign_id: Number(campaign) }),
    ...(note.trim() && { note: note.trim() }),
  };
  const missing = whatsMissing(body);

  const save = useMutation({
    mutationFn: () =>
      api<LogSaved>("/log", { method: "POST", brokerId: broker.id, body }),
    onSuccess: () => {
      queryClient.invalidateQueries(); // lists and deal pages now include the new event
      onSaved();
    },
  });
  const trySave = () => {
    setTried(true);
    if (missing === null && !save.isPending) save.mutate();
  };

  const dealData = groupDeals(deals.data ?? [], broker.id);
  const campaignData = (campaigns.data ?? [])
    .filter((c) => c.deal_slug === deal)
    .map((c) => ({ value: String(c.id), label: c.name }));

  return (
    <Stack>
      <SimpleGrid cols={2}>
        <BuyerPicker value={buyer} onChange={setBuyer} />
        <Select
          label="Deal"
          placeholder="Search deals"
          searchable
          clearable
          data={dealData}
          value={deal}
          onChange={(slug) => {
            setDeal(slug);
            setCampaign(null); // campaigns belong to one deal
          }}
          nothingFoundMessage="No deal by that name"
        />
      </SimpleGrid>

      <SegmentedControl
        fullWidth
        transitionDuration={0}
        data={LOG_TYPES}
        value={type}
        onChange={(value) => {
          setType(value as LogType);
          setChannel(null); // back to the new type's default
        }}
        aria-label="What happened"
      />

      {/* Each type's own fields, and only those. */}
      {TWO_WAY.includes(type) && (
        <SegmentedControl
          size="xs"
          transitionDuration={0}
          data={[
            { value: "out", label: "To buyer" },
            { value: "in", label: "From buyer" },
          ]}
          value={outbound ? "out" : "in"}
          onChange={(value) => setOutbound(value === "out")}
          aria-label="Direction"
          style={{ alignSelf: "flex-start" }}
        />
      )}
      {type === "diligence_question" && (
        <TextInput
          label="About"
          placeholder="churn, ad spend, supplier contracts…"
          value={topic}
          onChange={(event) => setTopic(event.currentTarget.value)}
          maxLength={200}
        />
      )}
      {type === "offer" && (
        <TextInput
          label="Amount"
          placeholder="250k, 1.2m or 250000"
          inputMode="decimal"
          value={amountText}
          onChange={(event) => setAmountText(event.currentTarget.value)}
          description={amount !== null ? money(amount) : undefined}
          error={amountText.trim() && amount === null ? "Like 250k, 1.2m or 250000" : undefined}
          w={220}
        />
      )}
      {type === "pass" && (
        <Select
          label="Reason"
          placeholder="Why they passed"
          data={Object.entries(PASS_REASONS).map(([value, label]) => ({ value, label }))}
          value={reason}
          onChange={setReason}
          w={260}
        />
      )}

      <Textarea
        label="Note"
        placeholder="What happened? Enter saves, Shift+Enter for a new line"
        autosize
        minRows={2}
        maxRows={8}
        maxLength={2000}
        value={note}
        onChange={(event) => setNote(event.currentTarget.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            trySave();
          }
        }}
      />

      {/* Rarely needed, so folded away: how it happened, and the campaign behind it. */}
      {more ? (
        <SimpleGrid cols={2}>
          <Select
            label="Channel"
            placeholder={type === "note" ? "Notes have no channel" : defaultChannel(type)}
            disabled={type === "note"}
            clearable
            data={Object.entries(CHANNELS).map(([value, label]) => ({ value, label }))}
            value={channel}
            onChange={(value) => setChannel(value as Channel | null)}
          />
          <Select
            label="Came from campaign"
            placeholder={deal ? "None" : "Pick a deal first"}
            disabled={!deal}
            clearable
            data={campaignData}
            value={campaign}
            onChange={setCampaign}
            nothingFoundMessage="This deal has no campaigns"
          />
        </SimpleGrid>
      ) : (
        <Anchor component="button" type="button" size="sm" onClick={() => setMore(true)}>
          Channel or campaign…
        </Anchor>
      )}

      {save.isError && <Alert color="red">{save.error.message}</Alert>}
      <Group justify="space-between">
        {/* Grey while filling in, orange once a save was tried: no scolding before typing. */}
        <Text size="xs" c={missing && tried ? "orange.8" : "dimmed"}>
          {missing ?? `Logged as ${broker.name}, at the current sim time`}
        </Text>
        {/* No loading spinner: saving takes milliseconds, so it would only flash. */}
        {/* Clickable even when incomplete: a click is how the broker asks "why can't I?" */}
        <Button
          variant={missing === null ? "filled" : "light"}
          disabled={save.isPending}
          onClick={trySave}
        >
          Save <Kbd ml={6} size="xs">Enter</Kbd>
        </Button>
      </Group>
    </Stack>
  );
}

/**
 * The first thing stopping a save, in words, or null. A quick mirror of the server's checks so
 * the button can say why it's off; the server still checks everything.
 */
function whatsMissing(body: LogInput): string | null {
  const who = body.buyer_id !== undefined || body.new_buyer !== undefined;
  if (!who && !body.deal) return "Pick a buyer or a deal.";
  if (NEEDS_BOTH.includes(body.type) && !(who && body.deal)) {
    return "This needs both a buyer and a deal.";
  }
  if (body.type === "diligence_question" && !body.topic) return "Say what the question is about.";
  if (body.type === "offer" && !body.amount) return "Add the offer's amount.";
  if (body.type === "pass" && !body.pass_reason) return "Pick why they passed.";
  if (body.type === "note" && !body.note) return "Write the note.";
  return null;
}

/** "250k", "1.2m", "$250,000" or "250000" → whole dollars, as the shorthand read them. */
function parseAmount(text: string): number | null {
  const match = text.replace(/[,\s]/g, "").match(/^\$?(\d+(?:\.\d+)?)([km]?)$/i);
  if (!match) return null;
  const unit = { "": 1, k: 1_000, m: 1_000_000 }[match[2].toLowerCase() as "" | "k" | "m"];
  const dollars = Math.round(Number(match[1]) * unit);
  return dollars > 0 ? dollars : null;
}

/** The channel the server picks when none is chosen: the shorthand's default. */
function defaultChannel(type: LogType): string {
  return `${CHANNELS[type === "call" ? "phone" : "platform"]} (usual)`;
}

/** Deals for the picker: the broker's own first, as they log against those most. */
function groupDeals(deals: DealRow[], brokerId: number) {
  const item = (d: DealRow) => ({ value: d.slug, label: d.name });
  const mine = deals.filter((d) => d.owner.id === brokerId).map(item);
  const others = deals.filter((d) => d.owner.id !== brokerId).map(item);
  return [
    { group: "Your deals", items: mine },
    { group: "Other deals", items: others },
  ].filter((group) => group.items.length > 0);
}

const NEW = "__new__"; // the "create this buyer" option's value

/**
 * Pick a buyer by searching their name or company, or create one from what was typed. Mantine's
 * Select can't create options, so this is its Combobox with a last "+ New buyer" option; picking
 * that option is the confirmation the old shorthand asked for with a checkbox.
 */
function BuyerPicker(props: { value: BuyerChoice; onChange: (value: BuyerChoice) => void }) {
  const { value, onChange } = props;
  const buyers = useQuery({ queryKey: ["buyers"], queryFn: () => api<BuyerOption[]>("/buyers") });
  const combobox = useCombobox({ onDropdownClose: () => combobox.resetSelectedOption() });
  const [search, setSearch] = useState(value?.name ?? "");

  const typed = search.trim();
  const shown = matchBuyers(buyers.data ?? [], typed);
  const exists = (buyers.data ?? []).some((b) => b.name.toLowerCase() === typed.toLowerCase());
  const canCreate = typed.length >= 2 && !exists;

  const pick = (option: string) => {
    const found = shown.find((b) => String(b.id) === option);
    const next = option === NEW ? { id: null, name: typed } : found ? found : null;
    onChange(next && { id: next.id, name: next.name });
    setSearch(next?.name ?? "");
    combobox.closeDropdown();
  };

  return (
    <Combobox store={combobox} onOptionSubmit={pick}>
      <Combobox.Target>
        <InputBase
          label="Buyer"
          data-autofocus
          placeholder={buyers.isPending ? "Loading buyers…" : "Search buyers, or type a new name"}
          value={search}
          onChange={(event) => {
            setSearch(event.currentTarget.value);
            onChange(null); // typing again un-picks; a buyer is chosen only from the list
            combobox.openDropdown();
            combobox.selectFirstOption();
          }}
          onClick={() => combobox.openDropdown()}
          onFocus={() => combobox.openDropdown()}
          onBlur={() => {
            combobox.closeDropdown();
            setSearch(value?.name ?? ""); // leave the box showing what's actually picked
          }}
          description={value?.id === null ? "New buyer: created when you save" : undefined}
          rightSection={
            value ? (
              <Combobox.ClearButton
                onClear={() => {
                  onChange(null);
                  setSearch("");
                }}
              />
            ) : (
              <Combobox.Chevron />
            )
          }
          rightSectionPointerEvents={value ? "all" : "none"}
          error={buyers.isError ? buyers.error.message : undefined}
        />
      </Combobox.Target>
      <Combobox.Dropdown>
        <Combobox.Options mah={260} style={{ overflowY: "auto" }}>
          {shown.map((b) => (
            <Combobox.Option key={b.id} value={String(b.id)}>
              {b.name}
              {b.company && (
                <Text span size="xs" c="dimmed" ml={8}>
                  {b.company}
                </Text>
              )}
            </Combobox.Option>
          ))}
          {canCreate && <Combobox.Option value={NEW}>+ New buyer "{typed}"</Combobox.Option>}
          {shown.length === 0 && !canCreate && (
            <Combobox.Empty>{typed ? "No buyer by that name" : "No buyers yet"}</Combobox.Empty>
          )}
        </Combobox.Options>
      </Combobox.Dropdown>
    </Combobox>
  );
}

/** Buyers with a word of their name or company starting with what was typed; all if nothing. */
function matchBuyers(buyers: BuyerOption[], typed: string): BuyerOption[] {
  const query = typed.toLowerCase();
  const starts = (text: string | null) =>
    (text ?? "").toLowerCase().split(/\s+/).some((word) => word.startsWith(query));
  return query ? buyers.filter((b) => starts(b.name) || starts(b.company)).slice(0, 8) : buyers;
}
