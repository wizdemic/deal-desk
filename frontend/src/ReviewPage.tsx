// The review queue (SPEC F0.6): what a chat import couldn't settle on its own. Three kinds,
// each with its own answer: who a sender is, whether to keep messages dated after the sim's
// now, and lines that couldn't be read. Answering one adds its messages to the deal's activity
// (or not) and takes it off the list.
//
// Your deals by default, the firm's with ?scope=firm, like Deals. The header shows the count.

import {
  Alert,
  Anchor,
  Box,
  Button,
  Group,
  Paper,
  SegmentedControl,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { api, type ReviewItem } from "./api";
import { useBroker } from "./broker";
import { type BuyerChoice, BuyerPicker } from "./BuyerPicker";
import { useClock } from "./ClockBar";
import { count, FIGURE, simDay, simDayTime } from "./format";

type Scope = "mine" | "firm";
const PROBLEMS_SHOWN = 3; // unreadable lines listed before "Show all"

/** How many items are open on the acting broker's deals: the number beside Review. */
export function useReviewCount() {
  const { broker } = useBroker();
  return useQuery({
    queryKey: ["review", broker.id, "count"],
    queryFn: () => api<{ open: number }>("/review/count", { brokerId: broker.id }),
    select: (reply) => reply.open,
  });
}

export function ReviewPage() {
  const { broker } = useBroker();
  const now = useClock().data?.sim_now;
  // The scope lives in the URL (?scope=firm), so a reload or a shared link keeps it.
  const [params, setParams] = useSearchParams();
  const scope: Scope = params.get("scope") === "firm" ? "firm" : "mine";
  const items = useQuery({
    queryKey: ["review", broker.id, scope],
    queryFn: () => api<ReviewItem[]>(`/review?scope=${scope}`, { brokerId: broker.id }),
  });

  return (
    <Stack maw={960}>
      <Group justify="space-between" align="flex-end">
        <div>
          <Title order={2}>
            Review{" "}
            {items.data && (
              <Text span c="dimmed" fw={400} inherit style={FIGURE}>
                {items.data.length}
              </Text>
            )}
          </Title>
          <Text size="sm" c="dimmed">
            What chat imports couldn't settle on their own.
          </Text>
        </div>
        <SegmentedControl
          size="xs"
          transitionDuration={0}
          data={[
            { value: "mine", label: "My deals" },
            { value: "firm", label: "Whole firm" },
          ]}
          value={scope}
          onChange={(value) =>
            setParams((current) => {
              if (value === "firm") current.set("scope", "firm");
              else current.delete("scope");
              return current;
            })
          }
          aria-label="Whose deals"
        />
      </Group>
      {items.isError && <Text c="red">{items.error.message}</Text>}
      {items.data?.length === 0 && (
        <Text size="sm" c="dimmed">
          Nothing to review.
        </Text>
      )}
      {now && items.data?.map((item) => <ReviewCard key={item.id} item={item} now={now} />)}
    </Stack>
  );
}

function ReviewCard({ item, now }: { item: ReviewItem; now: string }) {
  const { broker } = useBroker();
  const queryClient = useQueryClient();
  const answer = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) =>
      api<{ events: number }>(`/review/${item.id}/${path}`, {
        method: "POST",
        brokerId: broker.id,
        body,
      }),
    onSuccess: () => queryClient.invalidateQueries(), // the list, the count, the deal's activity
  });
  const send = (path: string, body?: unknown) => answer.mutate({ path, body });

  return (
    <Paper withBorder p="sm">
      <Stack gap="xs">
        <div>
          <Text fw={600} style={{ overflowWrap: "anywhere" }}>
            {title(item)}
          </Text>
          <Text size="xs" c="dimmed">
            <Anchor component={Link} to={`/deals/${item.deal.slug}`} inherit>
              {item.deal.name}
            </Anchor>{" "}
            · {item.filename} · imported {simDay(item.created_at, now)}
          </Text>
        </div>

        {item.kind === "unreadable_lines" ? (
          <Problems problems={item.problems} />
        ) : (
          <Sample item={item} now={now} />
        )}

        {item.kind === "unmatched_sender" && (
          <WhoIs item={item} pending={answer.isPending} send={send} />
        )}
        {item.kind === "future_messages" && (
          <Future item={item} now={now} pending={answer.isPending} send={send} />
        )}
        {item.kind === "unreadable_lines" && (
          <Group>
            <Button
              size="xs"
              variant="default"
              disabled={answer.isPending}
              onClick={() => send("dismiss")}
            >
              Dismiss
            </Button>
            <Text size="xs" c="dimmed">
              Nothing is lost: the file is kept as it was.
            </Text>
          </Group>
        )}
        {answer.isError && <Alert color="red">{answer.error.message}</Alert>}
      </Stack>
    </Paper>
  );
}

/** "Who is +65 9123 4567?", "3 messages dated after now", "2 lines couldn't be read" */
function title(item: ReviewItem): string {
  if (item.kind === "unmatched_sender") return `Who is ${item.sender_label}?`;
  if (item.kind === "future_messages") {
    return item.messages === 1
      ? "1 message dated after now"
      : `${count(item.messages)} messages dated after now`;
  }
  const n = item.problems.length;
  return n === 1 ? "1 line couldn't be read" : `${count(n)} lines couldn't be read`;
}

/** The first few messages the item is about, to recognise the sender or the conversation. */
function Sample({ item, now }: { item: ReviewItem; now: string }) {
  const more = item.messages - item.sample.length;
  return (
    <Stack gap={2}>
      {item.sample.map((m, i) => (
        <Text key={i} size="sm" lineClamp={2}>
          <Text span size="xs" c="dimmed" style={FIGURE}>
            {simDayTime(m.sent_at, now)}
          </Text>{" "}
          {item.kind === "future_messages" && <b>{m.sender}: </b>}
          {m.text || attachment(m.attachment)}
        </Text>
      ))}
      {more > 0 && (
        <Text size="xs" c="dimmed">
          and {count(more)} more
        </Text>
      )}
    </Stack>
  );
}

/** "(attachment: invoice.pdf)", "(attachment)" for media left out of the export, or nothing */
function attachment(name: string | null): string {
  if (name === null) return "";
  return name ? `(attachment: ${name})` : "(attachment)";
}

function Problems({ problems }: { problems: string[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? problems : problems.slice(0, PROBLEMS_SHOWN);
  return (
    <Stack gap={2}>
      {shown.map((problem, i) => (
        <Text key={i} size="sm" style={{ overflowWrap: "anywhere" }}>
          {problem}
        </Text>
      ))}
      {problems.length > PROBLEMS_SHOWN && (
        <Anchor
          component="button"
          type="button"
          size="xs"
          onClick={() => setAll(!all)}
          style={{ alignSelf: "flex-start" }}
        >
          {all ? "Show fewer" : `Show all ${count(problems.length)}`}
        </Anchor>
      )}
    </Stack>
  );
}

type Answering = {
  item: ReviewItem;
  pending: boolean;
  send: (path: string, body?: unknown) => void;
};

/** Pick the buyer (or type a new one's name), or say they're not a buyer. */
function WhoIs({ pending, send }: Answering) {
  const [buyer, setBuyer] = useState<BuyerChoice>(null);
  const save = () => {
    if (!buyer) return;
    send(
      "sender",
      buyer.id === null
        ? { role: "new_buyer", new_buyer_name: buyer.name }
        : { role: "buyer", buyer_id: buyer.id },
    );
  };
  return (
    <Group align="flex-end" gap="xs">
      <Box w={300}>
        <BuyerPicker label="This buyer" value={buyer} onChange={setBuyer} />
      </Box>
      <Button size="sm" disabled={!buyer || pending} onClick={save}>
        Save
      </Button>
      <Button
        size="sm"
        variant="subtle"
        disabled={pending}
        onClick={() => send("sender", { role: "skip" })}
      >
        Not a buyer
      </Button>
    </Group>
  );
}

/** Keep them once the clock has passed the latest, or drop them. */
function Future({ item, now, pending, send }: Answering & { now: string }) {
  const waiting = item.latest_at !== null && Date.parse(item.latest_at) > Date.parse(now);
  const why = !item.buyer
    ? "Say who the buyer in this chat is first: it's the other item for this file."
    : waiting
      ? `Keep them once the clock has passed ${simDayTime(item.latest_at!, now)}.`
      : `They'll join the deal's activity with ${item.buyer.name}.`;
  return (
    <Group gap="xs">
      <Button
        size="xs"
        disabled={!item.buyer || waiting || pending}
        onClick={() => send("future", { keep: true })}
      >
        Keep
      </Button>
      <Button
        size="xs"
        variant="subtle"
        disabled={pending}
        onClick={() => send("future", { keep: false })}
      >
        Drop
      </Button>
      <Text size="xs" c="dimmed">
        {why}
      </Text>
    </Group>
  );
}
