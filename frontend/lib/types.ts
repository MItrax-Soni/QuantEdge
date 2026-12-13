export type Market = "IN" | "US";

export interface User {
  id: number;
  email: string;
  display_name: string;
  default_market: Market;
  preferences: { risk_thresholds?: RiskThresholds };
  created_at: string;
}

export interface RiskThresholds {
  var_95_1d: number;
  max_drawdown: number;
  annualized_volatility: number;
  max_position_weight: number;
}

export interface Instrument {
  id: number;
  symbol: string;
  company_name: string;
  exchange: string;
  country: Market;
  currency: string;
  asset_type: "equity" | "etf" | "index";
  sector: string | null;
  provider: string;
  provider_symbol: string;
  is_active: boolean;
  is_benchmark: boolean;
}

export interface Snapshot {
  has_data: boolean;
  last_session?: string;
  last_close?: number;
  previous_close?: number | null;
  change_pct?: number | null;
  volume?: number;
  last_completed_exchange_session: string;
  is_stale?: boolean;
}

export interface InstrumentRow {
  instrument: Instrument;
  snapshot: Snapshot;
}

export interface Freshness {
  provider: string;
  provider_symbol: string;
  adjustment_policy: string;
  bar_count: number;
  first_session: string | null;
  last_session: string | null;
  last_completed_exchange_session: string;
  is_stale: boolean;
  last_fetch_at: string | null;
  last_fetch_status: string | null;
  last_fetch_error: string | null;
  last_successful_fetch_at: string | null;
  timezone: string;
  refresh_error?: string | null;
}

export interface MarketStatus {
  exchange: string;
  calendar: string;
  timezone: string;
  is_open: boolean;
  local_time: string;
  session_date: string | null;
  next_open_utc: string | null;
  next_close_utc: string | null;
  last_completed_session: string;
}

export interface Bar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  adj_close: number;
  volume: number;
}

export interface HistoryResponse {
  instrument_id: number;
  price_basis: string;
  currency: string;
  timezone: string;
  bars: Bar[];
  freshness: Freshness;
}

export interface IndicatorSeries {
  key: string;
  name: string;
  overlay: boolean;
  series: Record<string, (number | null)[]>;
}

export interface Job {
  id: number;
  kind: string;
  status: "queued" | "running" | "succeeded" | "failed";
  progress: number;
  message: string | null;
  error: string | null;
  entity_type: string | null;
  entity_id: number | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface Accepted {
  job_id: number;
  entity_id: number;
  status: string;
  detail?: Record<string, unknown> | null;
}

export interface ParamSpec {
  kind: "int" | "float";
  default: number;
  min: number;
  max: number;
  description: string;
}

export interface StrategyType {
  type: string;
  name: string;
  description: string;
  entry_logic: string;
  exit_logic: string;
  long_only: boolean;
  params: Record<string, ParamSpec>;
}

export interface StrategyConfig {
  params: Record<string, number>;
  sizing_method: "equal_weight" | "fixed_fraction";
  position_fraction: number | null;
  max_exposure: number | null;
  stop_loss_pct: number | null;
  take_profit_pct: number | null;
  rebalance: "on_signal";
}

export interface Strategy {
  id: number;
  name: string;
  strategy_type: string;
  description: string | null;
  config: StrategyConfig;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface StrategyVersion {
  id: number;
  version: number;
  strategy_type: string;
  config: StrategyConfig;
  created_at: string;
}

export type Metrics = Record<string, number | null>;

export interface BacktestRun {
  id: number;
  name: string;
  status: Job["status"];
  strategy_id: number | null;
  strategy_version_id: number | null;
  job_id: number | null;
  start_date: string;
  end_date: string;
  initial_capital: string;
  currency: string;
  instrument_ids: number[];
  benchmark_instrument_id: number | null;
  config: Record<string, unknown> & { strategy_type: string; strategy_version: number; strategy_config: StrategyConfig; fee_bps: number; slippage_bps: number; min_fee: number; rf_annual: number };
  assumptions: Record<string, string | number | null> | null;
  metrics: Metrics | null;
  benchmark_metrics: (Metrics & { symbol?: string; error?: string }) | null;
  data_reference: { instruments: Array<Record<string, string | number | null>>; load_start: string; open_positions_at_end?: Record<string, number> } | null;
  engine_version: string | null;
  error: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface EquityPoint {
  date: string;
  equity: number;
  cash: number;
  exposure: number;
  drawdown: number;
  benchmark: number | null;
  benchmark_drawdown: number | null;
}

export interface RoundTrip {
  instrument_id: number;
  entry_date: string | null;
  exit_date: string;
  quantity: number;
  entry_price: number;
  exit_price: number;
  pnl: number;
  return: number | null;
}

export interface BacktestTrade {
  id: number;
  instrument_id: number;
  side: "BUY" | "SELL";
  signal_date: string;
  executed_date: string;
  reference_price: string;
  execution_price: string;
  quantity: string;
  notional: string;
  fees: string;
  slippage_cost: string;
  realized_pnl: string | null;
  cash_after: string;
  position_after: string;
  reason: string | null;
}

export interface ModelRow {
  id: number;
  name: string;
  model_type: string;
  version: number;
  target: "return" | "direction" | "volatility";
  horizon: number;
  feature_version: string;
  instrument_ids: number[];
  config: Record<string, unknown> & { hyperparams?: Record<string, number>; seed?: number; n_folds?: number };
  status: "queued" | "running" | "ready" | "failed";
  is_promoted: boolean;
  promotion_reason: string | null;
  data_start: string | null;
  data_end: string | null;
  error: string | null;
  job_id: number | null;
  created_at: string;
  trained_at: string | null;
}

export interface Prediction {
  id: number;
  model_id: number;
  instrument_id: number;
  as_of_date: string;
  created_at: string;
  horizon: number;
  target: string;
  predicted_return: number | null;
  predicted_volatility: number | null;
  probability_up: number | null;
  interval_low: number | null;
  interval_high: number | null;
  interval_level: number | null;
  actual_return: number | null;
  actual_volatility: number | null;
  resolved_date: string | null;
}

export interface PaperPosition {
  instrument_id: number;
  symbol: string | null;
  exchange: string | null;
  quantity: string;
  average_cost: string;
  last_price: string | null;
  price_as_of: string | null;
  price_basis: string;
  market_value: string | null;
  unrealized_pnl: string;
  realized_pnl: string;
}

export interface PaperAccount {
  id: number;
  name: string;
  base_currency: "INR" | "USD";
  market: Market;
  initial_capital: string;
  cash_balance: string;
  reserved_cash: string;
  buying_power: string;
  positions_value: string;
  equity: string;
  total_pnl: string;
  realized_pnl: string;
  unrealized_pnl: string;
  fees_paid: string;
  fee_bps: string;
  min_fee: string;
  slippage_bps: string;
  epoch: number;
  created_at: string;
  last_reset_at: string | null;
  positions: PaperPosition[];
  simulation: true;
  notice: string;
}

export interface PaperOrder {
  id: number;
  paper_account_id: number;
  instrument_id: number;
  order_type: "MARKET" | "LIMIT";
  side: "BUY" | "SELL";
  quantity: string;
  limit_price: string | null;
  status: "PENDING" | "FILLED" | "REJECTED" | "CANCELLED";
  reject_reason: string | null;
  status_note: string | null;
  reserved_cash: string;
  created_at: string;
  updated_at: string;
}

export interface PaperTrade {
  id: number;
  paper_order_id: number;
  instrument_id: number;
  side: "BUY" | "SELL";
  quantity: string;
  reference_price: string;
  execution_price: string;
  notional: string;
  fees: string;
  slippage: string;
  realized_pnl: string | null;
  price_source: string;
  price_timestamp: string | null;
  executed_at: string;
}

export interface LedgerEntry {
  id: number;
  epoch: number;
  entry_type: string;
  amount: string;
  balance_after: string;
  paper_trade_id: number | null;
  description: string | null;
  created_at: string;
}

export interface Portfolio {
  id: number;
  name: string;
  base_currency: "INR" | "USD";
  created_at: string;
  positions: { instrument_id: number; quantity: string; average_price: string | null }[];
}

export interface ProviderHealth {
  provider: string;
  enabled: boolean;
  status: string;
  adjustment_policy: string;
  last_success_at: string | null;
  last_error_at: string | null;
  last_error: string | null;
  consecutive_failures: number;
  notes: string;
}
