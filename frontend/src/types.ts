export type OpportunityType =
  | "grant"
  | "fellowship"
  | "internship"
  | "competition"
  | "event"
  | "scholarship";

export type PipelineStatus =
  | "saved"
  | "preparing"
  | "applied"
  | "interview"
  | "accepted"
  | "rejected"
  | "withdrawn";

export interface Opportunity {
  id: number;
  title: string;
  organisation: string;
  type: OpportunityType;
  description: string;
  topic_tags: string[];
  region: string;
  eligibility_tags: string[];
  award_value: number;
  currency: string;
  award_value_usd_equiv: number;
  effort_hours_estimate: number;
  deadline: string | null;
  is_rolling: boolean;
  url: string;
  source: string;
  is_sample: boolean;
  pipeline_status: PipelineStatus | null;
  pipeline_notes: string;
  follow_up_date: string | null;
}

export interface RankingCriterion {
  criterion: string;
  raw_score: number;
  weight: number;
  contribution: number;
  detail: string;
}

export interface RankedOpportunity {
  opportunity: Opportunity;
  total_score: number;
  eligible: boolean;
  excluded_reason: string | null;
  criteria: RankingCriterion[];
  explanation: string;
}

export interface ProfileWeights {
  topic_fit: number;
  eligibility_match: number;
  deadline_urgency: number;
  effort_fit: number;
  value: number;
  type_preference: number;
}

export interface UserProfile {
  id: number;
  name: string;
  interest_tags: Record<string, number>;
  career_stage: string;
  region: string;
  weekly_available_hours: number;
  preferred_types: OpportunityType[];
  weights: ProfileWeights;
}

export interface ImportReport {
  format: "csv" | "json" | "ics";
  imported: number;
  duplicates_skipped: number;
  quarantined: number;
  errors: Array<{ row_number: number; error: string; raw_preview: string }>;
}

export interface DashboardStats {
  total_opportunities: number;
  by_type: Record<string, number>;
  deadlines_this_month: number;
  funnel: {
    total_opportunities: number;
    total_tracked: number;
    by_stage: Record<string, number>;
    conversion: {
      tracked_to_applied: number;
      applied_to_interview: number;
      interview_to_accepted: number;
    };
  };
  value_by_topic: Record<string, number>;
  reminders: {
    upcoming: Array<{ opportunity_id: number; title: string; due_at: string; days_left: number }>;
    overdue: Array<{ opportunity_id: number; title: string; reason: string; due_at: string }>;
  };
  data?: string;
}
