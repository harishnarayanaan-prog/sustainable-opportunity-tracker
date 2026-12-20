# Data Model (`opptracker`)

- **`opportunities`**: `id`, `title`, `organisation`, `type`, `description`, `topic_tags` (JSON list), `region`, `eligibility_tags` (JSON list), `award_value`, `currency`, `award_value_usd_equiv`, `effort_hours_estimate`, `deadline` (UTC ISO-8601), `is_rolling`, `posted_date`, `url`, `canonical_url`, `dedup_key` (UNIQUE), `source`, `is_sample`, `pipeline_status`, `pipeline_notes`, `follow_up_date`, `created_at`, `updated_at`.
- **`profiles`**: Single-user profile (`id = 1`) storing `interest_tags` (JSON map), `career_stage`, `region`, `weekly_available_hours`, `preferred_types`, `weights` (6 floats), `updated_at`.
- **`pipeline_history`**: Append-only audit trail (`opportunity_id`, `from_status`, `to_status`, `notes`, `changed_at`).
- **`saved_searches`**: Named filter/query presets (`name` UNIQUE, `query_params` JSON, `created_at`).
