import "@mantine/core/styles.css";
import "@mantine/charts/styles.css"; // after core: chart styles build on it

import { Combobox, createTheme, MantineProvider, Menu, Modal, Popover } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";

const queryClient = new QueryClient();

// No open/close animation anywhere: brokers open menus, dropdowns and the Log dialog many
// times a day (much of it by keyboard), where any animation reads as delay.
const INSTANT = { transitionProps: { duration: 0 } };
const theme = createTheme({
  components: {
    Combobox: Combobox.extend({ defaultProps: INSTANT }), // Select and other dropdowns
    Menu: Menu.extend({ defaultProps: INSTANT }),
    Modal: Modal.extend({ defaultProps: INSTANT }),
    Popover: Popover.extend({ defaultProps: INSTANT }),
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <MantineProvider theme={theme}>
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>
    </MantineProvider>
  </StrictMode>,
);
