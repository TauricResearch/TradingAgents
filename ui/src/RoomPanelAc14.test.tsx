import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { office } from "./fixtures";
import { OfficeView } from "./Office";

const TABLE: Record<string, [string, string]> = {
  market: ["#/?section=market", "Mở Dashboard"],
  strategy: ["#/control?filter=ranking", "Mở Điều khiển"],
  analysts: ["#/control?section=reports", "Mở Điều khiển"],
  trading: ["#/?section=holdings", "Mở Dashboard"],
  risk: ["#/?section=alerts", "Mở Dashboard"],
  account: ["#/account", "Mở Tài khoản"],
  news: ["#/control?filter=research", "Mở Điều khiển"],
  debate: ["#/control?filter=research", "Mở Điều khiển"],
};

afterEach(() => { cleanup(); window.location.hash = ""; });

test.each(Object.keys(TABLE))("AC-14 open link of %s matches the requirements table", async (id) => {
  window.location.hash = "";
  render(<OfficeView data={structuredClone(office)} />);
  await userEvent.click(document.querySelector(`.room[data-room="${id}"]`)!);
  await waitFor(() => expect(screen.getByRole("dialog")).toBeInTheDocument());
  const links = screen.getByRole("dialog").querySelectorAll("a.room-panel-open");
  expect(links).toHaveLength(1);
  expect(links[0]).toHaveAttribute("href", TABLE[id][0]);
  expect(links[0].textContent!.trim()).toContain(TABLE[id][1]);
});
