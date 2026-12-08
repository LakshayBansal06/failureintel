import * as RTooltip from "@radix-ui/react-tooltip";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DataTable } from "./DataTable";

const rows = [
  { id: "INC-0002", sev: "high", n: 2 },
  { id: "INC-0001", sev: "low", n: 9 },
  { id: "INC-0003", sev: "critical", n: 5 },
];
const ui = () =>
  render(
    <RTooltip.Provider>
      <DataTable
        name="incidents"
        rows={rows}
        rowId={(r) => r.id}
        height={300}
        columns={[
          { key: "id", header: "Incident" },
          { key: "sev", header: "Severity" },
          { key: "n", header: "Count", align: "right" },
        ]}
      />
    </RTooltip.Provider>,
  );

describe("DataTable", () => {
  it("filters rows and reports the count", () => {
    ui();
    expect(screen.getByText("3 / 3 rows")).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText("Filter rows…"), { target: { value: "critical" } });
    expect(screen.getByText("1 / 3 rows")).toBeInTheDocument();
  });
  it("sorts by a column header", () => {
    ui();
    const header = screen.getByRole("button", { name: /Count/ });
    fireEvent.click(header);
    const col = () => screen.getByRole("columnheader", { name: /Count/ });
    expect(col()).toHaveAttribute("aria-sort", "descending");
    fireEvent.click(header);
    expect(col()).toHaveAttribute("aria-sort", "ascending");
  });
  it("exposes export and column controls", () => {
    ui();
    expect(screen.getByRole("button", { name: "Export CSV" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Choose columns" })).toBeInTheDocument();
  });
});
