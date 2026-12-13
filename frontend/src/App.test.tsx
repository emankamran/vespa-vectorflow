import { screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import App from "./App";
import { renderWithProviders } from "./test/utils";

function renderApp(initialEntry = "/") {
  return renderWithProviders(
    <MemoryRouter initialEntries={[initialEntry]}>
      <App />
    </MemoryRouter>,
  );
}

describe("App shell", () => {
  it("renders all eight navigation items", () => {
    renderApp();
    for (const label of [
      "Overview",
      "Search Explorer",
      "Documents",
      "Ranking Playground",
      "Evaluations",
      "Experiments",
      "Performance Lab",
      "Settings",
    ]) {
      expect(screen.getByRole("link", { name: label })).toBeInTheDocument();
    }
  });

  it("renders the settings environment view", () => {
    // All eight pages are real since Phase 8.
    renderApp("/settings");
    expect(
      screen.getByRole("heading", { name: "Settings" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/never exposed/i)).toBeInTheDocument();
  });
});
