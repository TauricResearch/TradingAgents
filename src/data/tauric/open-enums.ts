// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * A Tauric document as this client reads it. A value marked `x-extensible-enum` may gain values in any
 * minor version, so its listed values (`enum`, or a single `const`) are dropped and any value of its type
 * is accepted. A discriminated union (one schema per value, as errors have one per code) may gain members
 * the same way, so its members' discriminating values are dropped too and it accepts any member that
 * matches one of them otherwise. Answers are checked, and their types generated, against this form of the
 * pinned document.
 */
type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
type Discriminator = { propertyName: string; mapping?: Record<string, string> };

const SCHEMA_REF = "#/components/schemas/";

export function openEnums<T>(document: T): T {
  // The members of each discriminated union, by schema name, with the property that tells them apart.
  const members = new Map<string, string>();
  const collect = (node: Json): void => {
    if (node === null || typeof node !== "object") return;
    if (Array.isArray(node)) {
      node.forEach(collect);
      return;
    }
    const discriminator = node.discriminator as Discriminator | undefined;
    for (const ref of Object.values(discriminator?.mapping ?? {})) {
      if (ref.startsWith(SCHEMA_REF))
        members.set(ref.slice(SCHEMA_REF.length), discriminator?.propertyName ?? "");
    }
    Object.values(node).forEach(collect);
  };
  collect(document as Json);

  const open = (node: Json, name?: string): Json => {
    if (Array.isArray(node)) return node.map((item) => open(item));
    if (node === null || typeof node !== "object") return node;
    const extensible = "x-extensible-enum" in node;
    const union = "discriminator" in node && Array.isArray(node.oneOf);
    const tag = name === undefined ? undefined : members.get(name);
    return Object.fromEntries(
      Object.entries(node).flatMap(([key, value]): [string, Json][] => {
        if (extensible && (key === "enum" || key === "const")) return [];
        // Members no longer exclude one another once their values are open.
        if (union && key === "discriminator") return [];
        if (union && key === "oneOf") return [["anyOf", open(value)]];
        if (key === "schemas" && value && typeof value === "object" && !Array.isArray(value)) {
          return [
            [key, Object.fromEntries(Object.entries(value).map(([schema, v]) => [schema, open(v, schema)]))],
          ];
        }
        if (tag && key === "properties" && value && typeof value === "object" && !Array.isArray(value)) {
          const { [tag]: discriminating, ...rest } = value as Record<string, Json>;
          const opened = Object.fromEntries(Object.entries(rest).map(([k, v]) => [k, open(v)]));
          if (discriminating && typeof discriminating === "object" && !Array.isArray(discriminating)) {
            const { const: _const, enum: _enum, ...type } = discriminating;
            opened[tag] = open(type);
          }
          return [[key, opened]];
        }
        return [[key, open(value)]];
      }),
    );
  };
  return open(document as Json) as T;
}
