import type { Settings } from "../config/settings.js";
import { endpointOf } from "../contracts/index.js";
export function webText(settings: Settings) {
  const secrets = [...settings.keys, settings.bse?.token].filter((value): value is string => Boolean(value));
  return (text: string) => {
    let result = text;
    for (const secret of secrets) result = result.replaceAll(secret, "[redacted]");
    return result.replace(/https?:\/\/[^\s)]+/g, (url) => endpointOf(url));
  };
}
