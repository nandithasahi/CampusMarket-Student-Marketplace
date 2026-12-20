import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { formatPrice } from "../pages/BrowsePage";

describe("formatPrice", () => {
  it("formats sell and lend prices cleanly", () => {
    expect(formatPrice(2500, "sell")).toBe("$25.00");
    expect(formatPrice(500, "lend")).toBe("$5.00 / lend");
    expect(formatPrice(0, "sell")).toBe("Free");
    expect(formatPrice(0, "lend")).toBe("Free to borrow");
  });
});

describe("StateViews", () => {
  it("renders loading, empty, and error states", () => {
    render(
      <div>
        <LoadingState message="Loading items..." />
        <EmptyState title="Nothing here" description="Post something!" />
        <ErrorState message="Server error" />
      </div>
    );
    expect(screen.getByText("Loading items...")).toBeInTheDocument();
    expect(screen.getByText("Nothing here")).toBeInTheDocument();
    expect(screen.getByText("Server error")).toBeInTheDocument();
  });
});
