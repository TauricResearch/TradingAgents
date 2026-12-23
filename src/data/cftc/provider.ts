// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/** CFTC as a provider: Commitments of Traders positioning by futures market. */
import type { DataProvider } from "../capabilities.js";
import type { CftcClient } from "./client.js";

export function cftcProvider(client: CftcClient): DataProvider {
  return {
    name: "CFTC",
    capabilities: {
      positioning: { commitments: (topic, query, call) => client.commitments(topic, query, call) },
    },
  };
}
