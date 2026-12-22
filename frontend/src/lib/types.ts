export type Area = 'overview' | 'finance' | 'experiment' | 'customers' | 'forecast' | 'data' | 'reports' | 'assistant' | 'admin'
export interface User { id: number; email: string; full_name: string; role: string; role_label: string; areas: Area[]; is_active: boolean; last_login_at: string | null }
export type MetricUnit = 'count' | 'inr' | 'pct' | 'minutes'

export interface Options {
  cities: string[]
  stores: { store_id: string; city: string; night_enabled: boolean }[]
  weeks: { week: number; start: string; end: string; since_launch: boolean }[]
  cohorts: number[]
  groups: string[]
  first_date: string
  last_date: string
  launch_date: string
}
export interface Kpi {
  key: string; name: string; unit: MetricUnit; value: number | null; numerator: number | null; denominator: number | null; previous: number | null; change: number | null
  change_unit: 'pct' | 'points'; higher_is_better: boolean | null; definition: string; formula: string; numerator_label: string; denominator_label: string; source: string
}
export interface CostBasis { key: 'full' | 'allocated' | 'none'; note: string }
export interface KpiResponse { kpis: Kpi[]; empty: boolean; comparison_period: { from: string; to: string } | null; cost_basis: CostBasis }

/** One aggregated row. Financial fields are missing for roles without finance access. */
export interface Row {
  city?: string; store?: string; week?: number; day?: string; hour?: number; period?: 'night' | 'day'; group?: string
  orders: number; gmv: number; refunds: number; discounts: number; delivery_fees: number; night_orders: number; on_time_orders: number; customers: number
  net_gmv: number; aov: number | null; night_share: number | null; on_time_pct: number | null; refund_rate: number | null; discount_rate: number | null; avg_delivery_minutes: number | null
  store_nights: number; zero_order_store_nights: number
  net_revenue?: number; rider_cost?: number; packaging_cost?: number; store_cost?: number; variable_margin?: number; contribution_margin?: number; margin_per_order?: number | null; cost_per_order?: number | null
}
export type Dimension = 'city' | 'store' | 'week' | 'day' | 'hour' | 'period' | 'group'
export interface Breakdown { by: Dimension[]; cost_basis: CostBasis; rows: Row[] }
export interface HeatmapData { rows: string[]; columns: (number | string)[]; metric: string; values: (number | null)[][]; orders: number[][] }
export interface OrdersPage { columns: string[]; rows: Record<string, string | number | boolean | null>[]; total: number; limit: number; offset: number }

export interface Insight {
  key: string; title: string; severity: 'critical' | 'warning' | 'clear' | 'skipped'; what: string; where: string; magnitude: string; metrics: { label: string; value: string }[]
  explanation: string; action: string; evidence: 'observed' | 'causal' | 'correlation'; evidence_note: string
}
export interface Anomaly { date: string; period: string; metric: string; label: string; unit: MetricUnit; value: number; expected: number; z: number; direction: 'above' | 'below' }

export interface Effect {
  key: string; metric: string; definition: string; unit: 'share' | 'orders' | 'INR' | 'nights'; denominator: string; causal: boolean; treatment: number; control: number; difference: number
  difference_ci: [number, number]; lift_pct: number | null; lift_ci_pct: [number, number] | null; p_value: number; p_value_holm: number | null; p_value_permutation: number | null; test: string
  effect_size: number; effect_size_name: string; minimum_detectable_difference: number; significant: boolean
}
export interface ExperimentResults {
  assigned_users: { treatment: number; control: number }; results: Effect[]; secondary: Effect[]; bootstrap_replicates: number; permutation_replicates: number
  covariate_adjusted: { key: string; raw_difference: number; adjusted_difference: number; adjusted_ci: [number, number] }[]
  incremental_economics: { extra_night_orders: number; margin_change_inr: number; margin_change_per_extra_order_inr: number; fee_waived_inr: number }
}
export interface ExperimentValidation {
  valid: boolean; checks: { check: string; passed: boolean; detail: string }[]; balance_note: string
  sample_ratio: { treatment: number; control: number; treatment_share: number; p_value: number; mismatch_detected: boolean }
  balance: { characteristic: string; treatment: number; control: number; standardised_difference: number; p_value: number }[]
}
export interface NoveltyWeek {
  study_week: number; week_since_launch: number; treatment_orders_per_user: number; control_orders_per_user: number; lift_pct: number; lift_ci_pct: [number, number]; p_value: number
  treatment_conversion: number; control_conversion: number; treatment_aov: number; control_aov: number; treatment_margin_per_user: number; control_margin_per_user: number
}
export interface Novelty {
  weeks: NoveltyWeek[]; separating_novelty: string[]
  trend: {
    verdict: 'declining' | 'increasing' | 'no_clear_trend'; lift_weeks_1_4_pct: number; lift_weeks_1_4_ci: [number, number]; lift_weeks_5_8_pct: number; lift_weeks_5_8_ci: [number, number]
    change_in_lift_points: number; change_in_lift_ci: [number, number]
  }
}

export interface ScenarioInputs {
  city?: string; delivery_fee_subsidy_inr?: number; fee_response?: 'none' | 'full_period' | 'late_period'; night_demand_change_pct?: number; rider_cost_change_pct?: number
  packaging_cost_change_pct?: number; store_cost_change_pct?: number; discount_rate_pct?: number; repeat_rate_pct?: number
}
export interface ScenarioBaseline {
  city: string; orders: number; aov: number; discount_rate: number; average_fee: number; average_subsidy: number; rider_cost: number; packaging_cost: number; store_cost: number; repeat_rate: number
  store_nights: number; night_customers: number; contribution_margin: number; contribution_margin_per_order: number
}
export interface ScenarioResult {
  name?: string; observed: ScenarioBaseline; changed_inputs: string[]; change_in_contribution_margin: number; margin_positive: boolean; assumptions: string[]
  projected: {
    orders: number; orders_per_store_night: number; net_revenue: number; rider_cost: number; packaging_cost: number; night_store_cost: number; variable_margin_per_order: number
    contribution_margin: number; contribution_margin_per_order: number | null
    break_even: {
      orders_per_store_night: number | null; demand_change_needed_pct: number | null; average_delivery_fee?: number; reachable_within_list_fee?: boolean; average_order_value?: number | null
      store_cost_per_store_night?: number; rider_cost_per_order?: number | null
    }
  }
}
export interface FeeOption {
  city: string; observed_mixed_fee: number; orders_per_store_night: number; everyone_pays_25: number; everyone_pays_25_late_lift: number; free_for_everyone: number; free_for_everyone_late_lift: number
  verdict_with_fee: 'positive' | 'borderline' | 'negative'
}

export interface SqlEvidence { title: string; sql: string; columns: string[]; rows: Record<string, unknown>[]; truncated: boolean }
export interface AssistantAnswer {
  status: 'answered' | 'unsupported' | 'refused'; engine: 'verified' | 'language_model' | 'none'; answer: string; facts: string[]; interpretation: string[]; calculation: string[]
  evidence: SqlEvidence[]; citations: { metric: string; definition: string; source: string }[]; warnings: string[]; suggestions: string[]
}
export type ReportBlock =
  | { type: 'heading'; text: string }
  | { type: 'paragraph'; text: string }
  | { type: 'bullets'; items: string[]; numbered: boolean }
  | { type: 'table'; title: string; columns: string[]; rows: (string | number | null)[][] }
export interface Report { key: string; title: string; reporting_period: string; data_refreshed_at: string; generated_at: string; methodology: string; blocks: ReportBlock[] }
export interface Schedule { id: number; report_key: string; file_format: 'pdf' | 'csv'; weekday: number; hour_ist: number; enabled: boolean; last_run_at: string | null; last_file: string | null; next_run_at: string | null }
export interface SavedView { id: number; kind: 'filters' | 'scenario'; name: string; payload: Record<string, unknown>; created_at: string }

export interface PipelineRun {
  id: number; run_uuid: string; status: 'RUNNING' | 'SUCCESS' | 'FAILED'; trigger: string; force: boolean; started_at: string; finished_at: string | null; duration_seconds: number | null
  stages: Record<string, { status: string; seconds?: number }> | null; error_message: string | null; data_quality_score: number | null
}
export interface RunDetail {
  run: PipelineRun
  files: { dataset: string; file_name: string; status: string; row_count: number | null; error_count: number; seconds: number | null; message: string | null }[]
  rejected_values: { dataset: string; source_row_number: number | null; column_name: string | null; error_type: string; raw_value: string | null; message: string }[]
  row_counts: Record<string, number> | null
  dbt: { models?: number; tests?: number; success?: boolean; failed?: { node: string; status: string }[] } | null
}
export interface Freshness {
  metrics_built_at: string; data_from: string; data_to: string; last_successful_run: { id: number; finished_at: string; score: number } | null
  datasets: { dataset: string; rows: number; checked_at: string; status: string }[]
}
export interface GlossaryEntry { key: string; name: string; unit: MetricUnit; definition: string; formula: string; numerator: string; denominator: string; source: string }
export interface AuditEvent { id: number; created_at: string; user_email: string | null; action: string; status: string; duration_ms: number | null; detail: Record<string, unknown> }
