// The "Demo / Worst case / …" switch for stress tests. Plain chrome, not part of the design
// under test: fixed bottom-centre, grey track, white pill, system font, no animation.
// The state lives in the URL path, so a reload keeps it.

import { Link } from "react-router";

export function DataToggle({ states, current }: { states: string[]; current: string }) {
  return (
    <nav
      style={{
        position: "fixed",
        bottom: 16,
        left: "50%",
        transform: "translateX(-50%)",
        display: "flex",
        gap: 2,
        padding: 3,
        background: "#e5e5e5",
        borderRadius: 999,
        font: "12px system-ui, sans-serif",
        zIndex: 1000,
      }}
    >
      {states.map((state) => (
        <Link
          key={state}
          to={`../${state}`}
          relative="path"
          style={{
            padding: "4px 12px",
            borderRadius: 999,
            color: "#222",
            textDecoration: "none",
            background: state === current ? "#fff" : "transparent",
            boxShadow: state === current ? "0 1px 2px rgba(0,0,0,0.15)" : "none",
          }}
        >
          {state}
        </Link>
      ))}
    </nav>
  );
}
