// SPDX-License-Identifier: Apache-2.0
/** The browser build replaces dist/web/assets.js with embedded browser assets after tsc. */
export const dashboardAssets: Readonly<Record<string, { contentType: string; body: string }>> = {};
