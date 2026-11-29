/// <reference types="bun" />

import { describe, expect, test } from "bun:test";
import { hostname } from "node:os";
import { isStale, startedOf } from "./lock.js";

const holder = (started?: string) => ({
  pid: 4242,
  host: hostname(),
  token: "holder-token",
  ...(started === undefined ? {} : { started }),
});

describe("startedOf", () => {
  test("reads macOS process start time as UTC through /bin/ps", async () => {
    let command = "";
    let args: string[] = [];
    let env: NodeJS.ProcessEnv | undefined;
    const result = await startedOf(4242, {
      platform: "darwin",
      run: async (file: string, runArgs: string[], runEnv?: NodeJS.ProcessEnv) => {
        command = file;
        args = runArgs;
        env = runEnv;
        return { stdout: "Thu Jan  1 00:00:01 1970\n" };
      },
    });

    expect(command).toBe("/bin/ps");
    expect(args).toEqual(["-p", "4242", "-o", "lstart="]);
    expect(env).toEqual({ TZ: "UTC" });
    expect(result.started).toBe("1000");
  });

  test("reads Windows process start time through PowerShell", async () => {
    let command = "";
    let args: string[] = [];
    const result = await startedOf(4242, {
      platform: "win32",
      run: async (file: string, runArgs: string[]) => {
        command = file;
        args = runArgs;
        return { stdout: "1970-01-01T00:00:01.000Z\r\n" };
      },
    });

    expect(command).toBe("powershell.exe");
    expect(args).toContain("-NoProfile");
    expect(args).toContain("-EncodedCommand");
    const encoded = args[args.indexOf("-EncodedCommand") + 1] ?? "";
    expect(Buffer.from(encoded, "base64").toString("utf16le")).toContain("Get-Process -Id 4242");
    expect(result.started).toBe("1000");
  });

  test("refuses a non-positive Windows pid before building a command", async () => {
    let called = false;
    const result = await startedOf(-1, {
      platform: "win32",
      run: async () => {
        called = true;
        return { stdout: "" };
      },
    });

    expect(called).toBe(false);
    expect(result.started).toBeUndefined();
  });
});

describe("isStale", () => {
  test("treats a recycled pid with another start time as stale", async () => {
    expect(
      await isStale(holder("1000"), {
        platform: "darwin",
        alive: () => true,
        run: async () => ({ stdout: "Thu Jan  1 00:00:02 1970\n" }),
      }),
    ).toBe(true);
  });

  test("keeps a live holder whose start time matches", async () => {
    expect(
      await isStale(holder("1000"), {
        platform: "darwin",
        alive: () => true,
        run: async () => ({ stdout: "Thu Jan  1 00:00:01 1970\n" }),
      }),
    ).toBe(false);
  });
});
