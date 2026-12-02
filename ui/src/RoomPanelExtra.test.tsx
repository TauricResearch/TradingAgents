import { act, cleanup, render, screen } from "@testing-library/react";
import type { OfficeData } from "./api";
import { office } from "./fixtures";
import { figure, OfficeView } from "./Office";

const clone = (): OfficeData => structuredClone(office);
const IDS = office.rooms.map((r) => r.id);

const setHash = async (hash: string) => {
  await act(async () => {
    window.location.hash = hash;
    await new Promise((r) => setTimeout(r, 20));
  });
};
const dialog = () => screen.queryByRole("dialog");

beforeEach(async () => { localStorage.clear(); await setHash(""); });
afterEach(() => { cleanup(); });

test("panel metrics keep the order, labels and figure() format of the card (AC-8)", async () => {
  for (const id of IDS) {
    await setHash(`#/office?room=${id}`);
    const data = clone();
    const r = data.rooms.find((x) => x.id === id)!;
    r.metrics[0] = { ...r.metrics[0], value: null };
    render(<OfficeView data={data} />);
    const d = dialog()!;
    const dts = [...d.querySelectorAll("dl.metrics dt")].map((e) => e.textContent);
    const dds = [...d.querySelectorAll("dl.metrics dd")].map((e) => e.textContent);
    expect(dts).toEqual(r.metrics.map((m) => m.label));
    expect(dds).toEqual(r.metrics.map((m) => figure(r.id, m).text));
    expect(dds[0]).toBe("—");
    cleanup();
  }
});

test("item and open links are plain links that the panel does not block (AC-13)", async () => {
  await setHash("#/office?room=trading");
  render(<OfficeView data={clone()} />);
  for (const sel of ["a.room-item", "a.room-panel-open"]) {
    const a = dialog()!.querySelector<HTMLAnchorElement>(sel)!;
    const ev = new MouseEvent("click", { bubbles: true, cancelable: true });
    act(() => { a.dispatchEvent(ev); });
    expect(ev.defaultPrevented).toBe(false);
  }
});
