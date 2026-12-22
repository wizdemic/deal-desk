// Picking a buyer by name or company, or creating one from what was typed. Used by the log
// form and by chat imports, which both need "this buyer, or a new one called…".

import { Combobox, InputBase, Text, useCombobox } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, type BuyerOption } from "./api";

/** A picked buyer; `id: null` is a new one, created by whoever saves the choice. */
export type BuyerChoice = { id: number; name: string } | { id: null; name: string } | null;

const NEW = "__new__"; // the "create this buyer" option's value

/**
 * Pick a buyer by searching their name or company, or create one from what was typed. Mantine's
 * Select can't create options, so this is its Combobox with a last "+ New buyer" option; picking
 * that option is the confirmation the old shorthand asked for with a checkbox.
 */
export function BuyerPicker(props: {
  value: BuyerChoice;
  onChange: (value: BuyerChoice) => void;
  label?: string;
  autoFocus?: boolean; // first field of a dialog: Mantine focuses it on open
}) {
  const { value, onChange, label = "Buyer", autoFocus = false } = props;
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
          label={label}
          data-autofocus={autoFocus || undefined}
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

/**
 * Buyers for whom every typed word starts a word of their name or company, in any order:
 * "aisha g", "galloway" and "aisha harbour" all find Aisha Galloway of Harbour Capital.
 * All buyers when nothing is typed.
 */
function matchBuyers(buyers: BuyerOption[], typed: string): BuyerOption[] {
  const typedWords = typed.toLowerCase().split(/\s+/).filter(Boolean);
  if (typedWords.length === 0) return buyers;
  const matches = (b: BuyerOption) => {
    const words = `${b.name} ${b.company ?? ""}`.toLowerCase().split(/\s+/);
    return typedWords.every((t) => words.some((word) => word.startsWith(t)));
  };
  return buyers.filter(matches).slice(0, 8);
}
