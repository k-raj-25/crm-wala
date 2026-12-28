import type { Accent, Appearance } from "@crm/ui";
export type Id = string;
export type User = { id: Id; name: string; email: string; avatar_url?: string | null; job_role?: string | null; phone?: string | null; email_verified: boolean; mfa_enabled: boolean; preferences: Preferences };
export type Preferences = { theme?: "light" | "dark" | "system"; accent?: Accent; date_format?: string; currency?: string; timezone?: string; locale?: string; default_pipeline_id?: string; dashboard_widgets?: string[]; sidebar_collapsed?: boolean };
export type LeadStatus = { key: string; label: string; color: string };
export type Access = { state: "full" | "grace" | "restricted" | "suspended"; reason: string | null; seconds_left: number | null; trial_stage: "day1" | "day2" | "final" | "expired" | null; ends_at: string | null };
export type Subscription = { plan_key: string; plan_name: string; status: string; interval: string | null; trial_ends_at: string | null; trial_started_at: string | null; current_period_end: string | null; grace_ends_at: string | null; cancel_at_period_end: boolean; access: Access };
export type Workspace = { status_style?: Record<string, { label?: string; color?: string }>; id: Id; name: string; slug: string; logo_url?: string | null; brand_color?: string | null; industry?: string | null; company_size?: string | null; website?: string | null; sales_model?: string | null; goals: string[]; timezone: string; currency: string; locale: string; onboarding_completed_at: string | null; onboarding_state: Record<string, unknown>; is_demo: boolean; sandbox_of?: Id | null; lead_statuses: LeadStatus[]; flat_statuses?: { key: string; label: string; color: string; base: string }[]; plan_key: string; hide_phones?: boolean; appearance?: AppearanceView; motivation?: { celebrate: boolean; sound: boolean; team_wins: boolean } };
/** Settings → Appearance: the owner's company look, this person's own changes (only light or dark while the owner has them off) and the result. */
export type AppearanceView = {
  company: Appearance & { allow_personal: boolean }; mine: Partial<Appearance>; effective: Appearance; can_edit: boolean; can_personalise: boolean;
};
export type Membership = { workspace_id: Id; name: string; slug: string; role: string; role_name: string; logo_url?: string | null; plan_key: string };
export type LanguageView = { company: import("@/lib/i18n").Lang; mine: import("@/lib/i18n").Lang | null; effective: import("@/lib/i18n").Lang; options: string[]; can_set_company: boolean };
export type Me = {
  user: User; workspaces: Membership[]; workspace: Workspace | null; impersonating: boolean; language?: LanguageView;
  role?: { key: string; name: string }; permissions?: string[]; features?: string[]; limits?: Record<string, number | null>; subscription?: Subscription;
};
export type PersonRef = { id: Id; name: string; avatar_url?: string | null; email?: string };
export type Related = { type: "lead" | "contact" | "company" | "deal"; id: Id; label: string };
export type Lead = {
  id: Id; first_name: string; last_name: string | null; name?: string; email: string | null; phone: string | null; alternate_phone: string | null; company_name: string | null; job_title: string | null; source: string | null; status: string;
  owner_id: Id | null; owner: PersonRef | null; score: number; score_reasons: { label: string; points: number }[]; tags: string[]; locations: string[]; location: string | null; description: string | null; custom: Record<string, unknown>;
  last_contacted_at: string | null; next_follow_up_at: string | null; created_at: string; /** days since it was added; working days since it became Connected (null until then) */ age_days: number; connected_at: string | null; connected_days: number | null; converted_at: string | null; converted_contact_id: Id | null; converted_deal_id: Id | null;
  intent: string | null; property_type: string | null; bhk: string | null; budget_min: number | null; budget_max: number | null; project_id: Id | null; unit_id: Id | null; project_name?: string | null; unit_label?: string | null;
};
export type Contact = {
  id: Id; first_name: string; last_name: string | null; name: string; email: string | null; phone: string | null; job_title: string | null; company_id: Id | null; company: { id: Id; name: string } | null;
  owner_id: Id | null; owner: PersonRef | null; location: string | null; socials: Record<string, string>; tags: string[]; description: string | null; custom: Record<string, unknown>;
  last_contacted_at: string | null; last_activity_at: string | null; created_at: string; avatar_url?: string | null; other_phones?: string[]; other_emails?: string[];
};
export type Company = {
  id: Id; name: string; website: string | null; industry: string | null; size: string | null; location: string | null; annual_revenue: number | null; phone: string | null; owner_id: Id | null; owner: PersonRef | null;
  tags: string[]; description: string | null; custom: Record<string, unknown>; contacts_count: number; open_deals_count: number; open_deals_value: number; created_at: string; last_activity_at: string | null;
};
export type Stage = { id: Id; name: string; position: number; probability: number; kind: "open" | "won" | "lost"; color: string | null; pipeline_id: Id };
export type Pipeline = { id: Id; name: string; is_default: boolean; currency: string; stages: Stage[] };
export type Deal = {
  id: Id; name: string; company: { id: Id; name: string } | null; contact: { id: Id; name: string } | null; company_id: Id | null; contact_id: Id | null; pipeline_id: Id; stage_id: Id;
  stage: { id: Id; name: string; kind: "open" | "won" | "lost"; color: string | null; position: number }; value: number; currency: string; probability: number; weighted_value: number; priority: "low" | "medium" | "high" | "urgent";
  expected_close_date: string | null; owner_id: Id | null; owner: PersonRef | null; source: string | null; tags: string[]; description: string | null; custom: Record<string, unknown>; status: "open" | "won" | "lost";
  unit_id?: Id | null; project_id?: Id | null; unit?: { id: Id; label: string | null } | null; project?: { id: Id; name: string | null } | null;
  visit_feedback?: { stage: FeedbackStage; label: string; feedback_id: Id } | null;
  lead_score: number; days_in_stage: number | null; created_at: string; closed_at: string | null; last_activity_at: string | null; lost_reason: string | null; position: number;
};
/** on time / late / done (no deadline) / pending (deadline ahead) / overdue / missed (a mandatory task not done on its day). */
export type TaskOutcome = "on_time" | "late" | "done" | "pending" | "overdue" | "missed" | null;
export type Task = {
  id: Id; title: string; description: string | null; assignee_id: Id | null; assignee: PersonRef | null; due_at: string | null; priority: "low" | "medium" | "high" | "urgent"; status: "todo" | "in_progress" | "completed" | "missed";
  kind: "task" | "follow_up" | "deadline"; related: Related[]; lead_id: Id | null; contact_id: Id | null; company_id: Id | null; deal_id: Id | null; completed_at: string | null; created_at: string;
  /** mandatory = the owner's daily task (can't be deleted or changed by the person); own = they made it; assigned = someone gave it. */
  source?: "mandatory" | "own" | "assigned"; mandatory?: boolean; routine_id?: Id | null; routine_day?: string | null; created_by?: Id | null; created_by_name?: string | null;
  started_at?: string | null; timer_started_at?: string | null; spent_seconds?: number; running?: boolean; target_minutes?: number | null; link?: string | null;
  late_seconds?: number | null; outcome?: TaskOutcome;
};
export type TaskRoutine = {
  id: Id; title: string; description: string | null; assign_mode: "everyone" | "roles" | "people"; role_keys: string[]; user_ids: Id[]; people: { id: Id; name: string }[];
  days: string[]; due_time: string; target_minutes: number | null; priority: Task["priority"]; link: string | null; active: boolean; next_on: string | null;
  today: { total: number; done: number }; created_by_name: string | null; created_at: string; made_today?: number; made_late?: boolean;
};
export type Note = { id: Id; body: string; author: PersonRef | null; pinned: boolean; created_at: string; related: Related[] };
export type Call = { id: Id; direction: string; status: string; outcome: string | null; phone: string | null; scheduled_at: string | null; occurred_at: string | null; duration_seconds: number | null; notes: string | null; owner: PersonRef | null; created_at: string; related: Related[]; has_recording?: boolean; data?: { ai?: import("./team-chat").AiNotes | null } };
export type Meeting = { id: Id; title: string; description: string | null; starts_at: string; ends_at: string; location: string | null; meeting_url: string | null; status: string; attendees: { name: string; email: string }[]; summary: string | null; owner: PersonRef | null; related: Related[]; kind?: string; recording_file_id?: string | null; ai?: import("./team-chat").AiNotes | null; has_transcript?: boolean; feedback?: { id: Id; status: string; stage: FeedbackStage; label: string; rating: number | null } | null };
export type FeedbackStage = "feedback_pending" | "follow_up_required" | "feedback_completed";
/** Client feedback after a site visit (see backend services/visit_feedback.py). */
export type VisitFeedback = {
  id: Id; meeting_id: Id; status: "pending" | "completed"; stage: FeedbackStage; stage_label: string; rating: number | null; property_rating: number | null; location_rating: number | null;
  liked: string | null; disliked: string | null; interest: string | null; concerns: string | null; next_action: string | null; answers: { question: string; answer: string }[];
  confirmation_file_id: Id | null; confirmation_kind: "signature" | "photo" | null; follow_up_at: string | null; follow_up_task_id: Id | null; reminders: { at: string }[];
  lead_id: Id | null; contact_id: Id | null; deal_id: Id | null; rep: PersonRef | null; completed_at: string | null; completed_by_user: PersonRef | null; created_at: string;
  visit: { id: Id; title: string; starts_at: string; location: string | null } | null; unit: { id: Id; label: string | null } | null; project: { id: Id; name: string | null } | null; related: Related[];
};
export type FeedbackOptions = { questions: string[]; stages: Record<FeedbackStage, string>; interest: Record<string, string>; next_actions: Record<string, string> };
export type EmailMsg = { id: Id; direction: "inbound" | "outbound"; status: string; error?: string | null; subject: string; body: string; from_address: string | null; to_addresses: string[]; sent_at: string | null; scheduled_at: string | null; opens: number; tracking_id: string | null; owner: PersonRef | null; created_at: string; related: Related[] };
export type Activity = { id: Id; type: string; title: string; body: string | null; occurred_at: string; user: PersonRef | null; related: Related[]; data: Record<string, unknown> };
export type Member = { id: Id; user_id: Id; name: string; email: string; avatar_url: string | null; status: string; role: { id: Id; key: string; name: string; rank: number }; team_id: Id | null; reports_to?: Id | null; has_phone?: boolean; last_login_at: string | null; joined_at: string; mfa_enabled: boolean };
export type Role = { id: Id; key: string; name: string; description: string | null; permissions: string[]; is_system: boolean; rank: number; workspace_id: Id | null };
export type Tag = { id: Id; name: string; color: string | null };
export type CustomFieldDef = { id: Id; entity_type: "lead" | "contact" | "company" | "deal" | "project" | "unit"; key: string; label: string; field_type: string; options: string[]; required: boolean; position: number; applies_sizes?: string[]; applies_kinds?: string[] };
export type SavedView = { id: Id; entity_type: string; name: string; filters: Record<string, string>; sort: string | null; columns: string[]; shared: boolean; owner_id: Id };
export type NotificationItem = { id: Id; type: string; title: string; body: string | null; link: string | null; read_at: string | null; created_at: string };
export type Plan = { key: string; name: string; tagline: string | null; currency: string; price_monthly: number | null; price_annual: number | null; limits: Record<string, number | null>; features: string[]; highlights: string[]; is_custom: boolean; is_trial: boolean };
export type CalendarEvent = { id: Id; kind: "meeting" | "site_visit" | "call" | "task" | "follow_up" | "deadline"; title: string; start: string; end: string; status: string; location?: string | null; priority?: string; entity: { type: string; id: Id } };
