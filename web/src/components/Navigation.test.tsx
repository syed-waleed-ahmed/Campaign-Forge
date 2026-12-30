import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { applyTheme } from "../lib/theme";
import { Navigation } from "./Navigation";

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
  applyTheme();
});

// On a phone this is a menu, and no style of the test says that the screen is wider.
const hidden = true;

function open(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Navigation account={<p>Someone</p>} />
    </MemoryRouter>,
  );
}

it.each([
  ["/", "Campaigns", "page"],
  ["/campaigns/cmp-1/brief", "Campaigns", "true"],
  ["/brands/ecosip", "Brands", "true"],
  ["/deliveries", "Settings", "true"],
])("marks the main page of %s", (path, name, current) => {
  open(path);
  const marked = screen
    .getAllByRole("link", { hidden })
    .filter((link) => link.hasAttribute("aria-current"));
  expect(marked.map((link) => link.textContent)).toEqual([name]);
  expect(marked[0]?.getAttribute("aria-current")).toBe(current);
});

const colours = () => document.documentElement.dataset["theme"];

it("keeps the colours that somebody chose, also after a reload", async () => {
  open("/");
  const radio = (name: string) => screen.getByRole<HTMLInputElement>("radio", { name, hidden });
  expect(radio("Like the system").checked).toBe(true);
  expect(localStorage).toHaveLength(0);

  await userEvent.click(radio("Dark"));
  expect(radio("Dark").checked).toBe(true);
  expect(colours()).toBe("dark");
  delete document.documentElement.dataset["theme"];
  applyTheme();
  expect(colours()).toBe("dark");

  await userEvent.click(radio("Like the system"));
  expect(colours()).toBeUndefined();
});

it("changes the colours in a browser that keeps nothing", async () => {
  const refuse = () => {
    throw new DOMException("No storage", "SecurityError");
  };
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(refuse);
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(refuse);
  open("/");
  await userEvent.click(screen.getByRole("radio", { name: "Light", hidden }));
  expect(colours()).toBe("light");
});
