import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const runtime = fileURLToPath(new URL("../.tradex/bse-mcp/", import.meta.url));
const requireRuntime = createRequire(join(runtime, "package.json"));
const wrapper = requireRuntime.resolve("nse-bse-mcp");
// require.resolve selects the CJS export. Patch the ESM instance the wrapper imports.
const apiRoot = dirname(dirname(createRequire(wrapper).resolve("nse-bse-api")));
const api = join(apiRoot, "dist", "index.js");
const { BSE } = await import(pathToFileURL(api));
const throttlePath = join(dirname(api), "bse", "utils", "throttle.js");
const { Throttle } = await import(pathToFileURL(throttlePath));

// The pinned wrapper returns prices alone. Preserve the listing and exchange
// observation time from the same upstream response as the last traded price.
BSE.prototype.quote = async function (scripcode) {
  if (!/^[0-9]{6}$/.test(scripcode)) throw new Error("Expected a six-digit BSE scrip code");
  await Throttle.check();
  const { data } = await this.request(`${BSE.apiUrl}/getScripHeaderData/w`, { scripcode });
  const { Header: header, Cmpname: company } = data;
  const price = Number(header.LTP);
  if (
    String(company.EquityScrips) !== scripcode ||
    !company.ShortN ||
    !header.Ason ||
    !Number.isFinite(price) ||
    price <= 0
  ) {
    throw new Error("BSE returned an incomplete or mismatched quote");
  }
  return {
    scripcode,
    symbol: company.ShortN,
    as_on: header.Ason,
    LTP: price,
  };
};

// Keep the unauthenticated MCP listener and its working files local.
process.chdir(runtime);
process.env.HOST = "127.0.0.1";
process.env.PORT = process.env.TRADINGAGENTS_BSE_MCP_PORT || "3000";
await import(pathToFileURL(wrapper));
