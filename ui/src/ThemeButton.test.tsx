import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, test, expect } from "vitest";
import html from "../index.html?raw";
import ThemeButton from "./ThemeButton";

const root = document.documentElement;

beforeEach(() => {
  localStorage.clear();
  root.removeAttribute("data-theme");
});

const button = () => screen.getByRole("button");

test("cycles Tối → Sáng → Theo hệ thống → Tối, setting data-theme and saving", () => {
  render(<ThemeButton />);
  expect(root).toHaveAttribute("data-theme", "dark");
  expect(button()).toHaveTextContent("◐ Tối");
  expect(button()).toHaveAccessibleName("Giao diện: Tối. Bấm để chuyển sang Sáng");
  expect(localStorage.getItem("theme")).toBeNull();

  fireEvent.click(button());
  expect(root).toHaveAttribute("data-theme", "light");
  expect(localStorage.getItem("theme")).toBe("light");
  expect(button()).toHaveAccessibleName("Giao diện: Sáng. Bấm để chuyển sang Theo hệ thống");

  fireEvent.click(button());
  expect(root).not.toHaveAttribute("data-theme");
  expect(localStorage.getItem("theme")).toBe("system");
  expect(button()).toHaveTextContent("◐ Theo hệ thống");
  expect(button()).toHaveAccessibleName("Giao diện: Theo hệ thống. Bấm để chuyển sang Tối");

  fireEvent.click(button());
  expect(root).toHaveAttribute("data-theme", "dark");
  expect(localStorage.getItem("theme")).toBe("dark");
});

/** The inline script of index.html, run as the browser would before React. */
const boot = () => new Function(/<script>([\s\S]*?)<\/script>/.exec(html)![1])();

test.each([
  [null, "dark", "Tối"],
  ["blue", "dark", "Tối"],
  ["dark", "dark", "Tối"],
  ["light", "light", "Sáng"],
  ["system", null, "Theo hệ thống"],
])("saved %j is kept after a reload, by the head script and the button", (saved, attr, label) => {
  if (saved) localStorage.setItem("theme", saved);
  root.setAttribute("data-theme", "stale");
  boot();
  expect(root.getAttribute("data-theme")).toBe(attr);
  render(<ThemeButton />);
  expect(root.getAttribute("data-theme")).toBe(attr);
  expect(button()).toHaveTextContent(`◐ ${label}`);
});

test("the head script comes before the app's module", () => {
  expect(html.indexOf('localStorage.getItem("theme")')).toBeLessThan(html.indexOf("</head>"));
});
