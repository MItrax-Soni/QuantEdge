/** Shapes and labels for the model registry / evaluation payloads returned by /models/*. */

export type MetricMap = Record<string, number | null>;

export interface ModelEvaluation {
  folds: { fold: number; train_start: string; train_end: string; test_start: string; test_end: string; purge_sessions: number; train_rows: number; test_rows: number; metrics: MetricMap; training_curve?: { epoch: number; train_loss: number; val_loss: number | null }[] }[];
  n_folds: number;
  task: "regression" | "classification";
  oos_rows: number;
  model: MetricMap;
  baselines: Record<string, MetricMap | number | null>;
  by_instrument?: Record<string, MetricMap>;
  by_regime?: Record<string, MetricMap>;
  calibration?: { bin: string; mean_predicted: number; observed_frequency: number; count: number }[];
  residual_quantiles?: { q05: number; q95: number; level: number };
  oos_sample?: { date: string; instrument_id: number; predicted: number; actual: number }[];
  permutation_importance?: { feature: string; importance: number; method: string }[];
  promotion?: { promoted: boolean; checks: { criterion: string; passed: boolean }[] };
  dataset?: { labelled_rows: number; first_date: string; last_date: string; instruments: number; benchmark_features: boolean; periods_per_year: number };
}

export interface ModelMetricsResponse {
  model_id: number;
  status: string;
  metrics: ModelEvaluation | null;
  feature_importance: { feature: string; importance: number; method: string }[] | null;
  is_promoted: boolean;
  promotion_reason: string | null;
  disclaimer: string;
}

export interface ModelCatalog {
  model_types: string[];
  default_hyperparams: Record<string, Record<string, number>>;
  targets: Record<string, string>;
  horizons: number[];
  feature_version: string;
  features: string[];
  disclaimer: string;
}

export const MODEL_LABEL: Record<string, string> = {
  baseline_mean: "Baseline (historical mean)",
  random_forest: "Random Forest",
  xgboost: "XGBoost",
  lstm: "LSTM (PyTorch)",
  tcn: "Temporal CNN (PyTorch)",
};

export const TARGET_LABEL: Record<string, string> = { return: "Forward return", direction: "Direction (P[up])", volatility: "Realized volatility" };

/** Metrics shown per task, with whether lower is better. */
export const METRIC_COLUMNS: Record<string, { key: string; label: string; lowerBetter: boolean; pct?: boolean }[]> = {
  return: [
    { key: "rmse", label: "RMSE", lowerBetter: true },
    { key: "mae", label: "MAE", lowerBetter: true },
    { key: "directional_accuracy", label: "Dir. acc.", lowerBetter: false, pct: true },
    { key: "correlation", label: "Corr.", lowerBetter: false },
  ],
  direction: [
    { key: "roc_auc", label: "ROC-AUC", lowerBetter: false },
    { key: "brier", label: "Brier", lowerBetter: true },
    { key: "log_loss", label: "Log loss", lowerBetter: true },
    { key: "accuracy", label: "Accuracy", lowerBetter: false, pct: true },
    { key: "f1", label: "F1", lowerBetter: false },
  ],
  volatility: [
    { key: "rmse", label: "RMSE", lowerBetter: true },
    { key: "mae", label: "MAE", lowerBetter: true },
    { key: "correlation", label: "Corr.", lowerBetter: false },
  ],
};

export const BASELINE_LABEL: Record<string, string> = {
  zero_return: "Zero return",
  historical_mean: "Historical mean",
  base_rate: "Base rate",
  trailing_realized_vol: "Trailing realized vol",
  ewma_vol_riskmetrics: "EWMA (RiskMetrics)",
};
