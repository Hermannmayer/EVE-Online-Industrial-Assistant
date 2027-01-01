import { describe, expect, it } from "vitest";
import { resolveAccountScopes } from "../EsiAuthTab";
import type { EsiAccountStatus, ScopeItem } from "../esiAuthTypes";

const catalog: ScopeItem[] = [
  {
    scope: "esi-skills.read_skills.v1",
    label: "Skills",
    description: "",
    access_type: "read_only",
    privacy_note: "",
    tier: "core",
    group: "core",
    default_enabled: true,
  },
  {
    scope: "esi-assets.read_assets.v1",
    label: "Assets",
    description: "",
    access_type: "read_only",
    privacy_note: "",
    tier: "optional",
    group: "personal_industry",
    default_enabled: false,
  },
  {
    scope: "esi-wallet.read_corporation_wallets.v1",
    label: "Corp Wallet",
    description: "",
    access_type: "read_only",
    privacy_note: "",
    tier: "optional",
    group: "corp_industry",
    default_enabled: false,
  },
];

const accounts: EsiAccountStatus[] = [
  {
    character_id: 2115252966,
    character_name: "Meyer Hermann",
    access_valid: true,
    access_expires_at: "",
    access_remaining_seconds: 600,
    has_refresh_token: true,
    granted_scopes: [
      "esi-skills.read_skills.v1",
      "esi-assets.read_assets.v1",
      "esi-wallet.read_corporation_wallets.v1",
    ],
    updated_at: "",
    storage_encryption: "Windows DPAPI",
  },
  {
    character_id: 2123135096,
    character_name: "MususuDesu",
    access_valid: true,
    access_expires_at: "",
    access_remaining_seconds: 600,
    has_refresh_token: true,
    granted_scopes: ["esi-skills.read_skills.v1"],
    updated_at: "",
    storage_encryption: "Windows DPAPI",
  },
];

describe("resolveAccountScopes", () => {
  it("returns granted scopes for selected character by id", () => {
    expect(resolveAccountScopes(accounts, catalog, 2115252966, "1")).toEqual([
      "esi-skills.read_skills.v1",
      "esi-assets.read_assets.v1",
      "esi-wallet.read_corporation_wallets.v1",
    ]);
  });

  it("switches to another character's actual granted scopes", () => {
    expect(resolveAccountScopes(accounts, catalog, 2123135096, "MususuDesu")).toEqual([
      "esi-skills.read_skills.v1",
    ]);
  });

  it("falls back to core defaults when character has no authorized token", () => {
    expect(resolveAccountScopes(accounts, catalog, 999999, "Unbound")).toEqual([
      "esi-skills.read_skills.v1",
    ]);
  });
});
