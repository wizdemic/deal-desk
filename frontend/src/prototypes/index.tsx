// Dev-only prototypes and stress tests (never shipped: App.tsx mounts this only in dev).
// Files under src/prototypes/ are throwaway; winners move into the real components.

import { Anchor, Stack, Title } from "@mantine/core";
import { Link, Route, Routes } from "react-router";

import { DealsTablePrototype } from "./deals-table/DealsTablePrototype";

export default function Prototypes() {
  return (
    <Routes>
      <Route index element={<PrototypeList />} />
      <Route path="deals-table/:state?" element={<DealsTablePrototype />} />
    </Routes>
  );
}

function PrototypeList() {
  return (
    <Stack>
      <Title order={3}>Prototypes</Title>
      <Anchor component={Link} to="deals-table/worst">
        Deals table: worst-case data (break-ui)
      </Anchor>
    </Stack>
  );
}
