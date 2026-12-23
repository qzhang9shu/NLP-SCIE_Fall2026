export interface TraceEvent {
  trace_id: string;
  seq: number;
  type: "user_input" | "tool_call" | "tool_result" | "error" | "final_answer";
  call_id: string | null;
  elapsed_ms: number;
  payload: any;
}

export interface Turn {
  question: string;
  answer: string;
  events: TraceEvent[];
  trace_id: string;
  config_id: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  turn_count: number;
}

export interface ConversationDetail {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  turns: Turn[];
}

export interface Preset {
  id: string;
  name: string;
  base_url: string;
  default_model: string;
  api_key_env: string;
  requires_key: boolean;
  verified: boolean;
  verified_at: string | null;
  note: string;
}

export interface ModelConfigItem {
  id: string;
  provider: string;
  base_url: string;
  model: string;
  timeout_s: number;
  temperature: number | null;
  max_tokens: number | null;
  has_key: boolean;
  key_source: "session" | "env" | "none" | "not_required";
  preset_name: string;
  verified: boolean;
  requires_key: boolean;
  created_at: string;
  updated_at: string;
}

export interface CheckStep {
  name: string;
  ok: boolean;
  detail: string;
}

export interface CheckResult {
  ok: boolean;
  latency_ms: number;
  steps: CheckStep[];
  error: null | { code: string; message: string; retryable: boolean };
}

export interface ModelListResult {
  ok: boolean;
  latency_ms: number;
  models: Array<{ id: string; name: string }>;
  error: null | { code: string; message: string; retryable: boolean };
}

export interface MetricValue {
  passed: number;
  total: number;
  rate: number | null;
}

export interface EvalSummary {
  run_id: string;
  variant: "A" | "B";
  split: string[];
  rule_version: string;
  created_at: string;
  today: string;
  cases_source?: string;
  case_count: number;
  model: { provider: string; base_url: string; model: string };
  metrics: {
    selection: MetricValue;
    invocation: MetricValue;
    completion: MetricValue;
    exception: MetricValue;
  };
  per_category?: Record<string, Record<string, any>>;
  unexpected_call_turns: number;
  failures: Array<{
    case_id: string;
    category: string;
    failure_reason: string;
    scores: Record<string, boolean | null>;
    actual: any[];
  }>;
}
