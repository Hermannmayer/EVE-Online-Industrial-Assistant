/**
 * 系统设置对话框的备份与 AI 配置响应类型。
 */

export interface BackupEntry {
  filename?: string;
  path?: string;
  mtime?: number | string;
  size?: number;
  size_kb?: number;
  created_at?: string;
}

export type BackupItem = BackupEntry | string;

export interface AiProviderPreset {
  id: string;
  name: string;
  base_url: string;
  default_model: string;
  fast_model?: string;
  protocol?: string;
  supports_image?: boolean;
  context_window?: number;
  requires_key?: boolean;
  supports_model_list?: boolean;
}

export interface AiConfigResp {
  configured: boolean;
  provider: string;
  protocol?: string;
  effective_protocol?: string;
  base_url: string;
  model: string;
  fast_model?: string;
  models: string[];
  api_key_masked: string;
  has_api_key: boolean;
  max_tokens: number;
  temperature: number;
  price_in: number;
  price_out: number;
  context_window: number;
  timeout?: number;
  supports_image: boolean;
  allow_lan: boolean;
  providers: AiProviderPreset[];
}

export interface AiUsageResp {
  today_calls?: number;
  today_tokens?: number;
  today_cost?: number;
  input_tokens?: number;
  output_tokens?: number;
  usage_text?: string;
}
