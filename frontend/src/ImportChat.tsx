// Importing a WhatsApp chat export into a deal (SPEC F0.4): pick the file, see what it holds,
// say who each sender is, import. Nothing is written until Import: the preview only reads.
//
// Dealdesk suggests "you" and any buyer it already knows by this phone number or name; the
// broker answers the rest. Only 1:1 chats are supported, so one sender at most can be the
// buyer. What can't be settled now (a sender to decide later, messages dated after the sim's
// now, unreadable lines) goes to the review queue, and the result says so.

import {
  Alert,
  Anchor,
  Button,
  FileInput,
  Group,
  Modal,
  Select,
  Stack,
  Table,
  Text,
} from "@mantine/core";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import {
  api,
  type ChatFile,
  type ChatImported,
  type ChatPreview,
  type ReviewKind,
  type SenderAnswer,
} from "./api";
import { useBroker } from "./broker";
import { type BuyerChoice, BuyerPicker } from "./BuyerPicker";
import { useClock } from "./ClockBar";
import { count, FIGURE, simDay } from "./format";

const MAX_BYTES = 2_000_000; // the server's limit (backend/dealdesk/importers/chat_export.py)

type Role = "you" | "buyer" | "skip" | "later";
type Answer = { role: Role | null; buyer: BuyerChoice };

const ROLES: { value: Role; label: string }[] = [
  { value: "you", label: "You" },
  { value: "buyer", label: "Buyer" },
  { value: "skip", label: "Not a buyer" },
  { value: "later", label: "Decide later" },
];

const REVIEW_KINDS: Record<ReviewKind, string> = {
  unmatched_sender: "a sender to identify",
  future_messages: "messages dated after now",
  unreadable_lines: "lines that couldn't be read",
};

export function ImportChat({ deal }: { deal: { slug: string; name: string } }) {
  const [opened, setOpened] = useState(false);
  return (
    <>
      <Button variant="default" size="xs" onClick={() => setOpened(true)}>
        Import chat
      </Button>
      <Modal
        opened={opened}
        onClose={() => setOpened(false)}
        title={`Import a WhatsApp chat into ${deal.name}`}
        size="lg"
      >
        {/* Mounted only while open, so every opening starts from a clean slate. */}
        {opened && <ImportFlow slug={deal.slug} onClose={() => setOpened(false)} />}
      </Modal>
    </>
  );
}

function ImportFlow({ slug, onClose }: { slug: string; onClose: () => void }) {
  const { broker } = useBroker();
  const queryClient = useQueryClient();
  const now = useClock().data?.sim_now;
  const [file, setFile] = useState<ChatFile | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [answers, setAnswers] = useState<Record<string, Answer>>({});
  const [tried, setTried] = useState(false); // an import was tried: say what's missing loudly

  const previewing = useMutation({
    mutationFn: (body: ChatFile) =>
      api<ChatPreview>("/imports/chat/preview", { method: "POST", brokerId: broker.id, body }),
    onSuccess: (p) => setAnswers(suggested(p)),
  });
  const preview = previewing.data;
  const senders: SenderAnswer[] = (preview?.senders ?? []).map((s) =>
    toSender(s.label, answers[s.label]),
  );
  const missing = preview ? whatsMissing(preview, answers) : "Pick the chat's file.";

  const save = useMutation({
    mutationFn: () =>
      api<ChatImported>("/imports/chat", {
        method: "POST",
        brokerId: broker.id,
        body: { ...file, deal: slug, senders },
      }),
    onSuccess: () => queryClient.invalidateQueries(), // activity, steps and the review count
  });

  const pick = async (picked: File | null) => {
    setFile(null);
    setFileError(null);
    setTried(false);
    previewing.reset();
    if (!picked) return;
    if (picked.size > MAX_BYTES) {
      setFileError("Over 2 MB: export the chat without media, or a shorter stretch of it.");
      return;
    }
    let content: string;
    try {
      content = await readBase64(picked);
    } catch {
      setFileError("Couldn't read that file. Try exporting the chat again.");
      return;
    }
    const chat = { filename: picked.name, content_base64: content };
    setFile(chat);
    previewing.mutate(chat);
  };
  const setDayFirst = (dayFirst: boolean) => {
    if (!file) return;
    const chat = { ...file, day_first: dayFirst };
    setFile(chat);
    previewing.mutate(chat);
  };
  const tryImport = () => {
    setTried(true);
    if (missing === null && !save.isPending) save.mutate();
  };

  if (save.data) return <Done result={save.data} onClose={onClose} />;

  return (
    <Stack>
      <FileInput
        label="Chat export"
        description="In WhatsApp: open the chat, then More › Export chat › Without media."
        placeholder="Pick the .txt file"
        accept=".txt,text/plain"
        clearable
        onChange={pick}
        error={fileError}
        data-autofocus
      />

      {previewing.isError && <Alert color="red">{previewing.error.message}</Alert>}

      {preview?.needs_date_order && (
        <Stack gap={6}>
          <Text size="sm">
            Every date in this file reads both ways, like 03/04. Which comes first?
          </Text>
          <Group gap="xs">
            <Button variant="default" size="xs" onClick={() => setDayFirst(true)}>
              The day (3 April)
            </Button>
            <Button variant="default" size="xs" onClick={() => setDayFirst(false)}>
              The month (March 4)
            </Button>
          </Group>
        </Stack>
      )}

      {preview && preview.already_imported && (
        <Alert color="gray" variant="light" title="Already imported">
          This file went into{" "}
          {preview.already_imported.deal ? (
            <Anchor component={Link} to={`/deals/${preview.already_imported.deal}`} inherit>
              {preview.already_imported.deal === slug
                ? "this deal"
                : preview.already_imported.deal}
            </Anchor>
          ) : (
            "Dealdesk"
          )}{" "}
          on {simDay(preview.already_imported.uploaded_at, now)}. Importing it again changes
          nothing.
        </Alert>
      )}

      {preview && preview.messages > 0 && !preview.already_imported && (
        <>
          <Text size="sm" style={{ fontVariantNumeric: "tabular-nums" }}>
            {summary(preview, now)}
          </Text>
          {preview.problems.length > 0 && (
            <Text size="xs" c="dimmed">
              {preview.problems.length === 1
                ? "1 line couldn't be read"
                : `${count(preview.problems.length)} lines couldn't be read`}
              : they'll go to review. {preview.problems[0]}
            </Text>
          )}
          <Table verticalSpacing={6} fz="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Sender</Table.Th>
                <Table.Th w={150}>Is</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {preview.senders.map((s) => {
                const answer = answers[s.label] ?? { role: null, buyer: null };
                const update = (next: Partial<Answer>) =>
                  setAnswers({ ...answers, [s.label]: { ...answer, ...next } });
                return (
                  <Table.Tr key={s.label}>
                    <Table.Td style={{ verticalAlign: "top" }}>
                      <Text size="sm" fw={600} style={{ overflowWrap: "anywhere" }}>
                        {s.label}
                      </Text>
                      <Text size="xs" c="dimmed" style={FIGURE}>
                        {s.messages === 1 ? "1 message" : `${count(s.messages)} messages`}
                        {s.suggested && " · recognised"}
                      </Text>
                      {answer.role === "buyer" && (
                        <BuyerPicker
                          label="Which buyer"
                          value={answer.buyer}
                          onChange={(buyer) => update({ buyer })}
                        />
                      )}
                    </Table.Td>
                    <Table.Td style={{ verticalAlign: "top" }}>
                      <Select
                        aria-label={`Who ${s.label} is`}
                        placeholder="Who is this?"
                        data={ROLES}
                        value={answer.role}
                        onChange={(role) => update({ role: role as Role | null })}
                        allowDeselect={false}
                      />
                    </Table.Td>
                  </Table.Tr>
                );
              })}
            </Table.Tbody>
          </Table>
        </>
      )}

      {save.isError && <Alert color="red">{save.error.message}</Alert>}
      <Group justify="space-between" wrap="nowrap">
        {/* Grey while answering, orange once an import was tried: no scolding before that. */}
        <Text size="xs" c={missing && tried ? "orange.8" : "dimmed"}>
          {missing ?? "Messages from you and the buyer join the deal's activity, on WhatsApp."}
        </Text>
        {/* Clickable even when incomplete: a click is how the broker asks "why can't I?" */}
        <Button
          variant={missing === null ? "filled" : "light"}
          disabled={save.isPending || preview?.already_imported != null}
          onClick={tryImport}
          style={{ flexShrink: 0 }}
        >
          Import
        </Button>
      </Group>
    </Stack>
  );
}

/** After the import: what was added, and what's waiting in review. */
function Done({ result, onClose }: { result: ChatImported; onClose: () => void }) {
  return (
    <Stack>
      <Text size="sm">{outcome(result)}</Text>
      {result.review.length > 0 && (
        <Text size="sm">
          For review: {result.review.map((kind) => REVIEW_KINDS[kind]).join(", ")}.{" "}
          <Anchor component={Link} to="/review" onClick={onClose} inherit>
            Open review
          </Anchor>
        </Text>
      )}
      <Group justify="flex-end">
        <Button onClick={onClose} data-autofocus>
          Done
        </Button>
      </Group>
    </Stack>
  );
}

/** "Stored 42 new messages; 40 join the deal's activity. Added Sam Okoro as a new buyer." */
function outcome(result: ChatImported): string {
  if (result.duplicate) return "This file was already imported: nothing changed.";
  const stored = result.messages === 1 ? "1 new message" : `${count(result.messages)} new messages`;
  const joined = result.events === 1 ? "1 joins" : `${count(result.events)} join`;
  const created = result.new_buyer ? ` Added ${result.new_buyer.name} as a new buyer.` : "";
  return `Stored ${stored}; ${joined} the deal's activity.${created}`;
}

/** "42 messages, Tue 22 Dec 2026 to Sun 3 Jan · 40 new · 2 dated after now go to review" */
function summary(p: ChatPreview, now?: string): string {
  const span =
    p.first_at && p.last_at ? `, ${simDay(p.first_at, now)} to ${simDay(p.last_at, now)}` : "";
  return [
    `${p.messages === 1 ? "1 message" : `${count(p.messages)} messages`}${span}`,
    p.new_messages !== p.messages &&
      `${count(p.new_messages)} new (the rest came with an earlier export)`,
    p.future_messages > 0 && `${count(p.future_messages)} dated after now will go to review`,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** Dealdesk's suggestions as starting answers; senders it doesn't know are left to the broker. */
function suggested(p: ChatPreview): Record<string, Answer> {
  return Object.fromEntries(
    p.senders.map((s) => [
      s.label,
      {
        role: s.suggested,
        buyer: s.suggested === "buyer" && s.buyer ? { id: s.buyer.id, name: s.buyer.name } : null,
      },
    ]),
  );
}

/** One sender's answer as the API takes it: a picked buyer, or a new one by the typed name. */
function toSender(label: string, answer: Answer | undefined): SenderAnswer {
  const role = answer?.role ?? "later";
  const buyer = answer?.buyer;
  if (role !== "buyer") return { label, role };
  if (buyer && buyer.id === null) return { label, role: "new_buyer", new_buyer_name: buyer.name };
  return { label, role: "buyer", ...(buyer && { buyer_id: buyer.id }) };
}

/**
 * The first thing stopping the import, in words, or null. A quick mirror of the server's
 * checks so the button can say why it's off; the server still checks everything.
 */
function whatsMissing(p: ChatPreview, answers: Record<string, Answer>): string | null {
  if (p.needs_date_order) return "Say which comes first in the dates.";
  if (p.already_imported) return "This file is already in Dealdesk.";
  if (p.messages === 0) return "No messages found: is this a WhatsApp chat export?";
  const unanswered = p.senders.find((s) => !answers[s.label]?.role);
  if (unanswered) return `Say who ${unanswered.label} is.`;
  const roles = p.senders.map((s) => answers[s.label]?.role);
  if (roles.filter((r) => r === "you").length > 1) return "Only one sender can be you.";
  if (roles.filter((r) => r === "buyer" || r === "later").length > 1) {
    return "Only 1:1 chats for now: one sender can be the buyer. Mark the others not a buyer.";
  }
  const noBuyer = p.senders.find(
    (s) => answers[s.label]?.role === "buyer" && !answers[s.label]?.buyer,
  );
  if (noBuyer) return `Pick which buyer ${noBuyer.label} is, or type a new name.`;
  return null;
}

/** The file's bytes as base64, as the API takes them. */
function readBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    // A data URL: "data:text/plain;base64,<the bytes>".
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}
