/** AI 投资简报面板的数据模型与 props 类型定义。 */

export type BriefScope = "market" | "watchlist" | "inventory";
export type HistoryFilter = "all" | "hit" | "miss" | "observing";

export interface AlertTrigger {
  kind?: string;
  severity?: string;
  type_id?: number;
  title?: string;
  detail?: string;
}

export interface AlertsResponse {
  count: number;
  triggers: AlertTrigger[];
  summary: string;
}

export interface PreviewResponse {
  scope: string;
  label: string;
  summary: string;
  region_id: number;
}

export interface TradingProfile {
  capital: string;
  focus: string;
  risk: string;
}

export interface BriefCard {
  category?: string;
  direction?: string;
  title?: string;
  reason?: string;
  evidence?: string;
  typeId?: number;
  type_id?: number;
  itemName?: string;
  item_name?: string;
  actionHint?: string;
  buyLine?: number | null;
  buy_line?: number | null;
  sellLine?: number | null;
  sell_line?: number | null;
  stopLoss?: number | null;
  stop_loss?: number | null;
  expectedRoiPct?: number | null;
  currentPriceText?: string;
  horizon?: string;
  confidence?: number;
  riskLevel?: string;
  diffBadge?: string;
}

export interface GenerateResponse {
  scope: string;
  summary: string[];
  cards: BriefCard[];
  mode_label: string;
  degraded: boolean;
  updated_at: string;
  profile?: TradingProfile;
  error?: string;
}

export interface BriefHistoryRow {
  createdAtText?: string;
  createdAt?: string;
  date?: string;
  scope?: string;
  category?: string;
  direction?: string;
  directionText?: string;
  title?: string;
  itemName?: string;
  name?: string;
  typeId?: number;
  type_id?: number;
  recPriceText?: string;
  curPriceText?: string;
  actualChangeText?: string;
  chgToken?: string;
  outcomeText?: string;
  outcomeToken?: string;
}

export interface HistoryStats {
  total: number;
  judged: number;
  hits: number;
  misses: number;
  observing: number;
  winRateText: string;
  avgChgText: string;
}

export interface HistoryResponse {
  items: BriefHistoryRow[];
  stats: HistoryStats;
  total: number;
}

export interface CardMenuState {
  x: number;
  y: number;
  card: BriefCard;
}

export type AskAiHandler = (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;

export interface AiInvestmentPaneProps {
  regionId: number;
  refreshToken?: number;
  onSelectItem?: (typeId: number, name: string) => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}
