import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, test, expect } from "vitest";
import PageSearch, { suggest } from "./PageSearch";

beforeEach(() => { window.location.hash = "#/"; });

const box = () => screen.getByRole("combobox", { name: "Tìm trang" });
const type = (value: string) => {
  box().focus();
  fireEvent.change(box(), { target: { value } });
};
const options = () => screen.queryAllByRole("option").map((o) => o.querySelector("span")?.textContent ?? o.textContent);
const press = (key: string) => fireEvent.keyDown(box(), { key });

test("placeholder names the search and the shortcut", () => {
  render(<PageSearch />);
  expect(box()).toHaveAttribute("placeholder", "Tìm trang… (Ctrl+K)");
});

test.each([{ ctrlKey: true }, { metaKey: true }])("%o+K focuses the box, selects its text and prevents the default", (mod) => {
  render(<><input aria-label="other" /><PageSearch /></>);
  fireEvent.change(box(), { target: { value: "back" } });
  screen.getByLabelText("other").focus();
  const allowed = fireEvent.keyDown(screen.getByLabelText("other"), { key: "k", ...mod });
  expect(allowed).toBe(false);
  expect(box()).toHaveFocus();
  const input = box() as HTMLInputElement;
  expect([input.selectionStart, input.selectionEnd]).toEqual([0, 4]);
});

test("matching ignores case and Vietnamese marks", () => {
  expect(suggest("dieu").map((s) => s.label)).toEqual(["Điều khiển", "Chart DIEU"]);
  expect(suggest("TAI").map((s) => s.label)).toEqual(["Tài khoản", "Chart TAI"]);
  expect(suggest("Điều khiển").map((s) => s.label)).toEqual(["Điều khiển"]);
  expect(suggest("van phong").map((s) => s.label)).toEqual(["Văn phòng AI"]);
});

test.each([
  ["t", false], ["tc", true], ["tcb", true], ["e1vfv", true], ["abcdef", false], ["t-b", false], [" tcb ", true],
])("chart suggestion for %j: %s", (query, offered) => {
  const last = suggest(query).at(-1);
  expect(last?.href.startsWith("#/chart/") ?? false).toBe(offered);
  if (offered) expect(last?.href).toBe(`#/chart/${query.trim().toUpperCase()}`);
});

test.each(["", "   "])("no list for %j", (query) => {
  render(<PageSearch />);
  type(query);
  expect(screen.queryByRole("listbox")).toBeNull();
  expect(box()).toHaveAttribute("aria-expanded", "false");
});

test("Enter opens the first suggestion, then clears and closes", () => {
  render(<PageSearch />);
  type("dieu");
  expect(box()).toHaveAttribute("aria-expanded", "true");
  expect(box()).toHaveAttribute("aria-controls", screen.getByRole("listbox").id);
  expect(screen.getByText("2 gợi ý")).toHaveAttribute("aria-live", "polite");
  press("Enter");
  expect(window.location.hash).toBe("#/control");
  expect(box()).toHaveValue("");
  expect(box()).not.toHaveFocus();
  expect(screen.queryByRole("listbox")).toBeNull();
});

test("arrows move the selection and wrap; Enter opens the selected one", () => {
  render(<PageSearch />);
  type("tai");
  const selected = () => screen.getAllByRole("option").map((o) => o.getAttribute("aria-selected"));
  expect(selected()).toEqual(["true", "false"]);
  press("ArrowDown");
  expect(selected()).toEqual(["false", "true"]);
  expect(box()).toHaveAttribute("aria-activedescendant", "search-opt-1");
  press("ArrowDown");
  expect(selected()).toEqual(["true", "false"]);
  press("ArrowUp");
  press("Enter");
  expect(window.location.hash).toBe("#/chart/TAI");
});

test("clicking a suggestion opens it", () => {
  render(<PageSearch />);
  type("back");
  expect(options()).toEqual(["Backtest", "Chart BACK"]);
  fireEvent.click(screen.getAllByRole("option")[0]);
  expect(window.location.hash).toBe("#/replay");
  expect(box()).toHaveValue("");
});

test("Escape clears and closes but keeps the focus", () => {
  render(<PageSearch />);
  type("dash");
  press("Escape");
  expect(box()).toHaveValue("");
  expect(box()).toHaveFocus();
  expect(screen.queryByRole("listbox")).toBeNull();
});

test("blur closes the list and keeps the text", () => {
  render(<PageSearch />);
  type("dash");
  fireEvent.blur(box());
  expect(screen.queryByRole("listbox")).toBeNull();
  expect(box()).toHaveValue("dash");
});

test("nothing found: one disabled row, and Enter does nothing", () => {
  render(<PageSearch />);
  type("không có trang");
  const [row, ...rest] = screen.getAllByRole("option");
  expect(rest).toHaveLength(0);
  expect(row).toHaveTextContent("Không tìm thấy");
  expect(row).toHaveAttribute("aria-disabled", "true");
  expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent("Không tìm thấy");
  press("Enter");
  expect(window.location.hash).toBe("#/");
  expect(box()).toHaveValue("không có trang");
});
