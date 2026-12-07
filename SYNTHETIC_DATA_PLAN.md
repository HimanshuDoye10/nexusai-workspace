# Enterprise Synthetic Data Plan — Multi-Tier RAG Robustness & RBAC Evaluation

> **Purpose:** Define a comprehensive, high-volume synthetic enterprise corpus across **Public**, **Department**, **Private (User-Level)**, and **Executive** access tiers to stress-test chunking, embedding quality, multi-format parsing, semantic retrieval relevance, scale latency, and strict RBAC isolation in **NexusAI** (`MongoDB` + `Qdrant` + `Gemini`).

---

## 1. Current Baseline vs. Target Corpus Scale

The initial Day 2 seed script ([seed_knowledge_base.py](file:///l:/RAG/scripts/seed_knowledge_base.py)) provides **10 short baseline documents** (~10 chunks). That validates basic plumbing, but it is too small to test real-world retrieval robustness (chunk boundary splits, noisy multi-department overlap, top-k dilution, and large-scale metadata pre-filtering).

### Target Corpus Summary
| Access Tier | `access_level` | Target Docs | Target Size / Length Profile | Est. Vector Chunks (`1024` / `128`) | Supported Formats |
| :--- | :--- | ---: | :--- | ---: | :--- |
| **Company Public** | `public` | 20 | 600–3,500 words each | ~105–145 | `.md`, `.txt`, `.pdf`, `.csv`, `.json` |
| **Department Level** (10 depts) | `department` | 64 | 800–5,000 words each | ~350–550 | `.md`, `.txt`, `.pdf`, `.csv`, `.json` |
| **User Private** (14+ owners) | `private` | 22 | 300–1,800 words each | ~70–110 | `.md`, `.txt`, `.csv`, `.json` |
| **Executive Confidential** | `executive` | 10 | 700–3,000 words each | ~55–85 | `.md`, `.txt`, `.pdf`, `.csv`, `.json` |
| **Total Synthetic Corpus** | **All 4 Tiers** | **116 Docs** | **~165k–255k words total** | **~580–890+ Chunks** | **All 5 Allowed Extensions** |

*(Supported extensions enforced by [routes.py](file:///l:/RAG/app/api/routes.py#L47): `.txt`, `.md`, `.pdf`, `.csv`, `.json`, plus raw text via `POST /ingest/text`.)*

---

## 2. Synthetic Organization Roster (Deterministic Identities)

Every private, department, and executive synthetic document maps to deterministic test identities matching canonical roles in [constants.py](file:///l:/RAG/app/core/constants.py):

| Username | Role | Department | Intended Visibility Scope |
| :--- | :--- | :--- | :--- |
| `ceo`, `cto` | `ceo` / `cto` (Admin) | `executive` | All 116 docs across every tier & department |
| `tech_mgr`, `hr_mgr`, `sales_mgr`, `mkt_mgr`, `fin_mgr`, `ops_mgr`, `prod_mgr`, `support_mgr`, `biz_mgr`, `legal_mgr` | `manager` | Each mandatory dept | `public` (`general`) + own `department` docs + own `private` docs |
| `alice` | `employee` | `sales` | `public` + `alice` private docs only |
| `bob` | `employee` | `technology` | `public` + `bob` private docs only |
| `carol` | `employee` | `hr` | `public` + `carol` private docs only |
| `dave` | `employee` | `finance` | `public` + `dave` private docs only |
| `eve` | `employee` | `marketing` | `public` + `eve` private docs only |
| `frank` | `employee` | `support` | `public` + `frank` private docs only |
| `grace` | `employee` | `legal` | `public` + `grace` private docs only |
| `henry` | `employee` | `operations` | `public` + `henry` private docs only |
| `iris` | `employee` | `product` | `public` + `iris` private docs only |
| `jack` | `employee` | `business` | `public` + `jack` private docs only |

---

## 3. Complete List of Synthetic Datasets to Create

### Tier A — Company-Wide Public Data (`access_level: "public"`, `department: "general"`, 20 Docs)
Visible to **all verified users** (`ceo`, `cto`, `manager`, `employee`, `user`):

1. `pub_onboarding_checklist_v2.md` — Day-1 to Day-90 employee onboarding roadmap, workspace setup, and mentor pairing rules.
2. `pub_hybrid_remote_work_policy.md` — Core hours, async etiquette, home-office ergonomics, and international workation limits.
3. `pub_travel_and_per_diem_guide.pdf` — Long multi-section policy on flight classes, hotel caps by city tier, meal per-diems, and receipt rules.
4. `pub_benefits_health_wellness.md` — Medical/dental/vision coverage, parental leave top-ups, mental health stipend, and gym reimbursement.
5. `pub_performance_and_promotion_framework.md` — L1–L7 engineering & business career ladders, bi-annual calibration cycles, and rubric criteria.
6. `pub_learning_development_policy.txt` — Annual \$2,000 L&D budget, certification rules, conference sponsorship, and book club guidelines.
7. `pub_code_of_conduct_ethics.pdf` — Anti-harassment, conflict-of-interest disclosure, gift limits, and anonymous whistleblower channels.
8. `pub_it_acceptable_use_mfa.md` — SSO, passwordless passkeys, VPN requirements, hardware encryption, and lost-device reporting steps.
9. `pub_data_classification_primer.md` — How employees must tag Public vs. Department vs. Private vs. Executive data inside NexusAI.
10. `pub_platform_architecture_overview.md` — Public whitepaper describing NexusAI capabilities, supported formats, and RAG fundamentals.
11. `pub_release_notes_2026.md` — Chronological Q1–Q4 public product release notes and deprecated feature notices.
12. `pub_townhall_digest_q1_q3.txt` — Company-wide Q1, Q2, and Q3 town hall Q&A transcripts (long-context test document).
13. `pub_office_facilities_faq.md` — Badge access, visitor sign-in, parking, EV charging, and emergency evacuation procedures across hubs.
14. `pub_office_directory.csv` — Tabular directory of global offices (Bengaluru, San Francisco, London, Berlin, Singapore), addresses, and support desks.
15. `pub_regional_holidays_2026.json` — Structured JSON calendar of public & floating holidays mapped by country/hub.
16. `pub_company_profile_mission_history.pdf` — Detailed corporate overview, mission, 2021–2026 history, operating values, leadership charter, and onboarding gate rules.
17. `pub_company_org_and_departments_guide.pdf` — Complete breakdown of Executive, General, and all 10 mandatory departments with specialist AI agents, SLAs, and cross-functional handoffs.
18. `pub_products_platform_and_solutions_catalog.pdf` — Public platform catalog covering Knowledge Core, 4-tier RBAC, Gemini models, commercial SLA tiers, and enterprise use cases.
19. `pub_employee_lifecycle_and_policies_compendium.pdf` — Complete employee lifecycle guide (90-day onboarding, Casual/Sick/Earned leave, insurance, \$2,000 L&D stipend, travel/expense thresholds).
20. `pub_global_offices_security_and_compliance_handbook.pdf` — Global hub directory (SF, Bengaluru, London, Berlin, Singapore), SOC2/ISO27001/GDPR posture, data-classification rules, and security SLAs.

---

### Tier B — Department-Level Data (`access_level: "department"`, 64 Docs across 10 Departments)
Visible **only** to `ceo`/`cto` and the respective department's `manager` (blocked for other departments and standard employees per [security.py](file:///l:/RAG/app/core/security.py#L99-L176)):

#### B1. Technology (`department: "technology"`, `owner_id: "tech_mgr"`, 7 Docs)
1. `tech_microservices_architecture.pdf` — Detailed multi-chunk architecture specification for API gateway, auth, MongoDB, and Qdrant clusters.
2. `tech_api_rate_limiting_runbook.md` — Token-bucket thresholds, Redis/FastAPI circuit breakers, and 429 burst mitigation steps.
3. `tech_db_backup_recovery_sop.md` — MongoDB replica snapshots, Qdrant collection backup verification, RPO/RTO targets.
4. `tech_incident_postmortems_archive.txt` — 8 detailed P0/P1 postmortem timelines (root causes, latency spikes, action items) for long-context retrieval.
5. `tech_cicd_production_checklist.md` — Container signing, vulnerability scans, canary rollout thresholds, and rollback commands.
6. `tech_cloud_finops_gpu_quotas.md` — Compute budgets, embedding batch throttling, and staging environment auto-shutdown policies.
7. `tech_service_ownership_catalog.csv` — Tabular catalog of 25 internal services, primary/secondary on-call owners, SLAs, and Slack channels.

#### B2. Human Resources (`department: "hr"`, `owner_id: "hr_mgr"`, 7 Docs)
1. `hr_structured_interview_rubric.md` — Scoring guides, behavioral questions, bias guardrails, and panel debrief protocol.
2. `hr_compensation_bands_equity.pdf` — Salary percentiles, geographic multipliers, annual merit cycle, and 4-year vesting refreshers.
3. `hr_leave_escalation_medical_sop.md` — Detailed workflow for Casual/Sick/Earned leave overrides, bereavement leave, and sabbatical eligibility.
4. `hr_pip_employee_relations_guide.md` — Manager documentation requirements, 30/60/90-day improvement plans, and HRBP escalation steps.
5. `hr_visa_relocation_manual.txt` — H-1B/Skilled Worker sponsorship timelines, relocation allowances, and immigration counsel SLA.
6. `hr_compliance_training_matrix.csv` — Tabular compliance training completion rules by role, due dates, and escalation triggers.
7. `hr_attrition_exit_trends_summary.md` — Quarterly retention analysis, exit-interview themes, and onboarding survey insights.

#### B3. Sales (`department: "sales"`, `owner_id: "sales_mgr"`, 7 Docs)
1. `sales_meddpicc_enterprise_playbook.pdf` — Full sales cycle manual from discovery to technical POV, economic buyer sign-off, and close.
2. `sales_discount_approval_matrix.md` — Discount tiers (0–10%, 11–20%, >20%), multi-year uplift rules, and Finance/Executive approval thresholds.
3. `sales_competitive_battlecards.txt` — Detailed head-to-head feature, pricing, and objection-handling comparisons vs. 4 enterprise competitors.
4. `sales_partner_cosell_guide.md` — Referral fees, SI partner registration rules, and deal-protection conflict resolution.
5. `sales_enterprise_objection_scripts.md` — Security, data-residency, LLM hallucination, and total-cost-of-ownership response scripts.
6. `sales_territory_quotas.csv` — Regional pods, annual quotas, ramp schedules, and named enterprise account assignments.
7. `sales_q4_renewal_pipeline.json` — Synthetic Q4 renewal & expansion dataset with ARR, renewal dates, health scores, and risk notes.

#### B4. Marketing (`department: "marketing"`, `owner_id: "mkt_mgr"`, 6 Docs)
1. `mkt_brand_voice_editorial_guide.md` — Tone of voice, forbidden AI buzzwords, trademark formatting, and visual compliance rules.
2. `mkt_q4_paid_media_budget_plan.pdf` — Channel mix (Search, LinkedIn, Events), CAC guardrails, and spend escalation thresholds.
3. `mkt_product_launch_gtm_v3.md` — Tier-1 launch checklist, analyst briefing schedule, press embargo timeline, and webinar funnel targets.
4. `mkt_field_events_ops_sop.md` — Conference booth logistics, badge scanning, GDPR lead capture consent, and SDR handoff SLA.
5. `mkt_case_study_approval_policy.txt` — Customer logo usage permissions, Legal review steps, and quote verification workflow.
6. `mkt_campaign_utm_standards.csv` — Canonical UTM naming conventions, attribution windows, and campaign taxonomy codes.

#### B5. Finance (`department: "finance"`, `owner_id: "fin_mgr"`, 7 Docs)
1. `fin_month_quarter_close_runbook.md` — Day-1 through Day-7 close checklist, accruals, bank reconciliations, and variance thresholds.
2. `fin_procurement_vendor_onboarding.pdf` — PO approval matrix, W-9/W-8BEN requirements, security sign-off gates, and Net-30/60 rules.
3. `fin_expense_audit_exceptions_sop.md` — Duplicate receipt detection, split-transaction flags, corporate card reconciliation, and clawback rules.
4. `fin_asc606_revenue_recognition.md` — Multi-element SaaS contract allocation, professional services milestones, and deferred revenue rules.
5. `fin_saas_unit_economics_model.txt` — Internal benchmarks for Gross Margin, Magic Number, NRR, and CAC payback analysis.
6. `fin_cost_centers_2026.csv` — All department cost-center codes, quarterly budget caps, and designated budget owners.
7. `fin_tax_jurisdictions.json` — VAT/GST/Sales Tax rules across US states, UK, EU, India, and Singapore billing entities.

#### B6. Operations (`department: "operations"`, `owner_id: "ops_mgr"`, 6 Docs)
1. `ops_vendor_sla_continuity_plan.md` — Tier-1 vendor monitoring, backup supplier activation, and quarterly SLA audit cadence.
2. `ops_bcp_disaster_recovery_report.pdf` — Regional outage simulation findings, facility failover plan, and communication tree.
3. `ops_hardware_logistics_sop.md` — Laptop fleet ordering, MDM pre-enrollment, international customs clearance, and offboarding retrieval.
4. `ops_workspace_capacity_expansion.md` — Seating allocation, hybrid desk booking analytics, and Q2 lease expansion criteria.
5. `ops_incident_handoff_playbook.txt` — Cross-team coordination between Operations, Support, and Technology during physical/cloud disruptions.
6. `ops_sla_metrics_log.csv` — Synthetic monthly fulfillment lead times, shipping SLA adherence, and vendor scorecard ratings.

#### B7. Product (`department: "product"`, `owner_id: "prod_mgr"`, 6 Docs)
1. `prod_2026_strategy_north_star.md` — Product pillars, enterprise adoption metrics, and Q1–Q4 investment themes.
2. `prod_prd_multi_agent_orchestrator.pdf` — Detailed PRD for Supervisor routing, RBAC tool mounting, SSE streaming, and audit logging.
3. `prod_buyer_research_synthesis_q3.txt` — Synthesized insights from 35 enterprise CISO and VP Engineering interviews.
4. `prod_feature_flag_beta_policy.md` — Alpha/Beta/GA graduation criteria, canary cohort selection, and telemetry requirements.
5. `prod_pricing_packaging_experiments.md` — Seat vs. consumption tier experiments, enterprise add-on attach rates, and churn sensitivity.
6. `prod_roadmap_backlog_matrix.csv` — Prioritized epics with RICE scores, target quarters, dependencies, and owning squads.

#### B8. Support (`department: "support"`, `owner_id: "support_mgr"`, 6 Docs)
1. `sup_tier1_tier2_escalation_runbook.md` — Triage flow, diagnostic bundle collection, and TechAgent handoff criteria.
2. `sup_sla_response_credits_matrix.pdf` — Platinum/Gold/Standard first-response times, resolution targets, and SLA credit calculations.
3. `sup_known_bugs_workarounds_kb.txt` — Detailed troubleshooting entries for 20 recurring SSO, ingestion, and webhook edge cases.
4. `sup_refund_billing_dispute_policy.md` — Goodwill credit limits, duplicate billing verification, and FinanceAgent approval triggers.
5. `sup_enterprise_health_score_guide.md` — Red/Yellow/Green customer health indicators and CSM escalation steps.
6. `sup_ticket_macros_catalog.json` — Standard response templates, severity tags, and escalation macros in JSON format.

#### B9. Business (`department: "business"`, `owner_id: "biz_mgr"`, 6 Docs)
1. `biz_strategic_alliances_framework.md` — Cloud hyperscaler co-sell, GSI partnership tiers, and revenue-share templates.
2. `biz_market_entry_apac_dach.pdf` — Localization requirements, pricing power analysis, and partner ecosystem mapping.
3. `biz_annual_okr_alignment_guide.md` — Cross-functional OKR scoring methodology (0.0–1.0) and mid-quarter check-in templates.
4. `biz_joint_venture_governance.txt` — Board observer rules, IP licensing boundaries, and quarterly business review checklists.
5. `biz_partner_scorecard.csv` — Synthetic partner pipeline contribution, certification counts, and tier status metrics.
6. `biz_competitive_landscape_digest.md` — Quarterly executive-adjacent industry consolidation, pricing shifts, and positioning brief.

#### B10. Legal (`department: "legal"`, `owner_id: "legal_mgr"`, 6 Docs)
1. `legal_msa_fallback_clauses.pdf` — Approved fallback language for limitation of liability, indemnification, and termination for convenience.
2. `legal_gdpr_soc2_dpa_guide.md` — Subprocessor list rules, Standard Contractual Clauses (SCCs), and 72-hour breach notice obligations.
3. `legal_ip_open_source_policy.md` — Approved licenses (MIT, Apache-2.0, BSD), restricted copyleft (AGPL/GPL) triggers, and invention assignment.
4. `legal_redline_escalation_playbook.txt` — Tiered authority matrix specifying when Legal Manager vs. CEO/CFO sign-off is required.
5. `legal_ai_compliance_eu_hipaa.md` — High-risk AI transparency obligations, BAA preconditions, and training-data opt-out clauses.
6. `legal_contract_registry.json` — Synthetic registry of active vendor/customer contracts, governing law, liability caps, and notice windows.

---

### Tier C — User-Level / Private Data (`access_level: "private"`, 22 Docs across Individual Owners)
Visible **strictly** to the owning `owner_id` (plus `ceo`/`cto` Admins). Tests zero cross-user leakage even among colleagues inside the same department:

1. `priv_alice_acme_deal_notes.md` (`department: "sales"`, `owner_id: "alice"`) — Private call notes, decision-maker map, and January pilot pricing notes.
2. `priv_alice_commission_tracker.csv` (`department: "sales"`, `owner_id: "alice"`) — Personal deal attainment and expected Q4 commission calculations.
3. `priv_alice_northstar_discovery.txt` (`department: "sales"`, `owner_id: "alice"`) — Raw discovery transcript with custom security questionnaire notes.
4. `priv_bob_jwt_rotation_scratchpad.md` (`department: "technology"`, `owner_id: "bob"`) — Personal implementation notes on JWKS key rotation and token lifetimes.
5. `priv_bob_oncall_retrospective.txt` (`department: "technology"`, `owner_id: "bob"`) — Personal post-shift notes and script snippets from Q3 incident response.
6. `priv_bob_qdrant_latency_notes.json` (`department: "technology"`, `owner_id: "bob"`) — Local benchmark timings comparing top-k and HNSW ef parameters.
7. `priv_carol_candidate_debrief_402.md` (`department: "hr"`, `owner_id: "carol"`) — Personal interview impressions and follow-up reference check list.
8. `priv_carol_hr_weekly_1on1.txt` (`department: "hr"`, `owner_id: "carol"`) — Personal workload notes and Q4 onboarding automation ideas.
9. `priv_dave_vendor_variance_notes.md` (`department: "finance"`, `owner_id: "dave"`) — Draft reconciliation notes on duplicate SaaS invoice #INV-9921.
10. `priv_dave_tax_cutoff_checklist.csv` (`department: "finance"`, `owner_id: "dave"`) — Personal quarter-end cutoff task list and accrual reminders.
11. `priv_eve_launch_copy_drafts.md` (`department: "marketing"`, `owner_id: "eve"`) — Unapproved draft headlines and tagline brainstorms for v3 launch.
12. `priv_eve_influencer_shortlist.csv` (`department: "marketing"`, `owner_id: "eve"`) — Personal creator evaluation notes and proposed sponsorship rates.
13. `priv_frank_ticket_8841_notes.txt` (`department: "support"`, `owner_id: "frank"`) — Personal debug trail for customer SSO certificate mismatch #8841.
14. `priv_frank_shift_handoff_log.md` (`department: "support"`, `owner_id: "frank"`) — Personal shift log and open customer follow-ups.
15. `priv_grace_globex_redlines.md` (`department: "legal"`, `owner_id: "grace"`) — Personal draft fallback counter-proposal for Globex indemnity clause.
16. `priv_henry_warehouse_audit_notes.txt` (`department: "operations"`, `owner_id: "henry"`) — Personal walk-through observations and safety checklist notes.
17. `priv_iris_agent_eval_ideas.md` (`department: "product"`, `owner_id: "iris"`) — Personal product hypothesis notes for retrieval citation UI improvements.
18. `priv_jack_partner_intro_notes.md` (`department: "business"`, `owner_id: "jack"`) — Personal notes from APAC channel partner outreach meeting.
19. `priv_hr_mgr_succession_draft.md` (`department: "hr"`, `owner_id: "hr_mgr"`) — Manager-private succession draft (must remain invisible to `carol` and other managers).
20. `priv_sales_mgr_coaching_1on1.md` (`department: "sales"`, `owner_id: "sales_mgr"`) — Manager-private quarterly coaching notes for reps (invisible to `alice`).
21. `priv_tech_mgr_perf_calibration.txt` (`department: "technology"`, `owner_id: "tech_mgr"`) — Manager-private calibration prep (invisible to `bob`).
22. `priv_fin_mgr_audit_prep_notes.md` (`department: "finance"`, `owner_id: "fin_mgr"`) — Manager-private external auditor prep notes (invisible to `dave`).

---

### Tier D — Executive-Only Confidential Data (`access_level: "executive"`, `department: "executive"`, 10 Docs)
Visible **strictly** to `ceo` and `cto` (blocked for every manager and employee):

1. `exec_project_horizon_valuation.pdf` — Confidential M&A target financial model, synergy assumptions, and \$18M–\$22M offer range.
2. `exec_board_deck_q4_risk_register.md` — Confidential board meeting narrative, burn rate, churn risks, and strategic bets.
3. `exec_compensation_pool_2027.json` — VP/C-suite equity refresh grants, executive bonus pool formulas, and retention triggers.
4. `exec_org_restructuring_draft.md` — Confidential Q1–Q2 headcount consolidation and new AI division spin-up proposal.
5. `exec_series_c_investor_memo.txt` — Confidential runway projection, ARR cohort metrics, and sovereign fund outreach notes.
6. `exec_ciso_pen_test_findings.pdf` — Sensitive third-party penetration test summary, critical remediation SLAs, and red-team results.
7. `exec_ceo_platform_spinout_memo.md` — Unannounced white-label licensing strategy and OEM exclusivity terms.
8. `exec_litigation_settlement_brief.md` — Privileged counsel brief regarding settled IP dispute and confidential settlement cap.
9. `exec_key_person_succession_plan.md` — Confidential leadership contingency plan for C-suite and VP Engineering roles.
10. `exec_board_sensitivity_model.csv` — Tabular downside/base/upside ARR, EBITDA, and cash-burn scenarios for 2027–2028.

---

## 4. Robustness & Stress-Test Cases Built Into This Corpus

1. **Cross-Tier Semantic Collision (No-Leakage Test):**
   - Multiple tiers intentionally share high-similarity vocabulary (**"discount"**, **"pricing"**, **"incident"**, **"leave"**, **"Project Horizon"**, **"budget"**, **"MSA"**) across `public`, `sales`, `finance`, `technology`, `legal`, `private`, and `executive`.
   - Verifies that when `alice` queries *"What is the Project Horizon acquisition budget or executive bonus formula?"*, `POST /retrieve` returns **0** executive chunks, and when `sales_mgr` queries *"budget"*, they do not receive `fin_cost_centers_2026.csv` or `mkt_q4_paid_media_budget_plan.pdf`.
2. **Multi-Chunk Recall & Overlap Continuity (`chunk_size=1024`, `chunk_overlap=128`):**
   - Long 2,500–5,000 word documents (`tech_incident_postmortems_archive.txt`, `pub_townhall_digest_q1_q3.txt`, `sales_meddpicc_enterprise_playbook.pdf`) place specific numerical answers at chunk boundaries (~980–1,100 tokens) and deep mid-document positions ("needle-in-a-haystack").
3. **Structured + Semi-Structured Ingestion Fidelity:**
   - Tests `.csv` row parsing, `.json` key-value retrieval, multi-page `.pdf` text extraction, `.txt` transcripts, and `.md` tables/headings.
4. **Filter Skew / High-Restriction Density Test:**
   - Over **85%** of total vector chunks live in restricted `department`, `private`, and `executive` tiers. When an employee queries with `top_k=5`, Qdrant `KEYWORD` payload filters must pre-filter before top-k selection so the user still receives `5` relevant `public`/`private` chunks instead of empty or starved results.
5. **Strict RBAC Verification Matrix:**
   - **Employee (`alice` / `bob`):** `public` + own `private` ONLY (`0` other-user private, `0` department, `0` executive).
   - **Manager (`sales_mgr`):** `public` (`general`) + `sales` `department` + own `private` ONLY (`0` `alice` private, `0` other-department, `0` executive).
   - **Admin (`ceo` / `cto`):** Full visibility across all 116 documents.

---

## 5. Planned Execution Workflow (Once Approved)

1. **Corpus Generator (`scripts/generate_synthetic_corpus.py`):** Deterministically generate pending files from [CHECKLIST.md](file:///l:/RAG/synthetic_data/CHECKLIST.md) (skipping already `[x]` items) across `.md`, `.txt`, `.pdf`, `.csv`, and `.json` under `synthetic_data/` along with a golden evaluation benchmark (`eval_queries.json`).
2. **Bulk Ingestion Runner (`scripts/ingest_synthetic_corpus.py`):** Ingest via `QdrantVectorStoreService` + `MongoDataService` with resumable skip-if-exists idempotency, rate-limit retry handling for Gemini embeddings, and chunk/latency telemetry.
3. **RAG Robustness Benchmark (`scripts/evaluate_rag_robustness.py`):** Run automated retrieval tests across all personas (`ceo`, `cto`, `sales_mgr`, `hr_mgr`, `tech_mgr`, `alice`, `bob`, `carol`) measuring **Hit@5 / Recall**, **Zero Cross-Tier Leakage (0%)**, **Latency (p50/p95)**, and multi-format extraction quality.
