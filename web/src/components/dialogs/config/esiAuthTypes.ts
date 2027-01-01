/**
 * ESI 授权标签页共享类型与时间格式化辅助函数。
 */

export interface ScopeItem {
  scope: string;
  label: string;
  description: string;
  access_type: "read_only" | "ui_action";
  privacy_note: string;
  tier: "core" | "optional";
  group?: "core" | "personal_industry" | "corp_industry" | "other_extensions";
  required_role?: string;
  default_enabled: boolean;
}

export interface EsiAccountStatus {
  character_id: number;
  character_name: string;
  access_valid: boolean;
  access_expires_at: string;
  access_remaining_seconds: number;
  has_refresh_token: boolean;
  granted_scopes: string[];
  updated_at: string;
  storage_encryption: string;
}

export interface EsiStatusResponse {
  client_id: string;
  default_client_id?: string;
  is_custom_client_id?: boolean;
  callback_url: string;
  ccp_manage_url: string;
  privacy_notice: string;
  scope_catalog: ScopeItem[];
  accounts: EsiAccountStatus[];
}

export interface EsiAuthTabProps {
  /** Currently selected local character's ESI character ID, if bound. */
  selectedCharacterId?: number;
  /** Currently selected local character's ESI name or display name. */
  selectedCharacterName?: string;
  /** Notify parent dialog to refresh character list after auth/revoke. */
  onAuthChanged?: () => void;
}
