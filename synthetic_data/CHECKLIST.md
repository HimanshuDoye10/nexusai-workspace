# Synthetic Data Generation Checklist

> **Rule — Do Not Regenerate Completed Items:**  
> Before generating any synthetic file, check this checklist. **Skip every item marked `[x]`** (already generated under `l:\RAG\synthetic_data\`) and only generate items marked `[ ]`. Mark `[x]` immediately once a file is created.

**Master Plan:** [SYNTHETIC_DATA_PLAN.md](file:///l:/RAG/SYNTHETIC_DATA_PLAN.md)  
**Storage Root:** `l:\RAG\synthetic_data\`

---

## Generation Progress Summary

| Tier | `access_level` | Generated | Remaining | Total Planned |
| :--- | :--- | ---: | ---: | ---: |
| **Tier A — Company Public** | `public` | 6 | 14 | 20 |
| **Tier B — Department Level (10 depts)** | `department` | 1 | 63 | 64 |
| **Tier C — User Private (15 owners)** | `private` | 3 | 21 | 24 |
| **Tier D — Executive Confidential** | `executive` | 0 | 10 | 10 |
| **Total** | **All 4 Tiers** | **10** | **108** | **118** |

---

## Tier A — Company-Wide Public Data (`access_level: "public"`, `department: "general"`, `owner_id: "ceo"`)

- [ ] `public/pub_onboarding_checklist_v2.md`
- [x] `public/pub_hybrid_remote_work_policy.md` — Generated (`public`, `general`, `ceo`)
- [ ] `public/pub_travel_and_per_diem_guide.pdf`
- [ ] `public/pub_benefits_health_wellness.md`
- [ ] `public/pub_performance_and_promotion_framework.md`
- [ ] `public/pub_learning_development_policy.txt`
- [ ] `public/pub_code_of_conduct_ethics.pdf`
- [ ] `public/pub_it_acceptable_use_mfa.md`
- [ ] `public/pub_data_classification_primer.md`
- [ ] `public/pub_platform_architecture_overview.md`
- [ ] `public/pub_release_notes_2026.md`
- [ ] `public/pub_townhall_digest_q1_q3.txt`
- [ ] `public/pub_office_facilities_faq.md`
- [ ] `public/pub_office_directory.csv`
- [ ] `public/pub_regional_holidays_2026.json`
- [x] `public/pub_company_profile_mission_history.pdf` — Generated (`public`, `general`, `ceo`, 3 pages)
- [x] `public/pub_company_org_and_departments_guide.pdf` — Generated (`public`, `general`, `ceo`, 4 pages)
- [x] `public/pub_products_platform_and_solutions_catalog.pdf` — Generated (`public`, `general`, `ceo`, 3 pages)
- [x] `public/pub_employee_lifecycle_and_policies_compendium.pdf` — Generated (`public`, `general`, `ceo`, 3 pages)
- [x] `public/pub_global_offices_security_and_compliance_handbook.pdf` — Generated (`public`, `general`, `ceo`, 3 pages)

---

## Tier B — Department-Level Data (`access_level: "department"`)

### B1. Technology (`department: "technology"`, `owner_id: "tech_mgr"`)
- [ ] `department/technology/tech_microservices_architecture.pdf`
- [ ] `department/technology/tech_api_rate_limiting_runbook.md`
- [ ] `department/technology/tech_db_backup_recovery_sop.md`
- [x] `department/technology/tech_incident_postmortems_archive.txt` — Generated (`department`, `technology`, `tech_mgr`)
- [ ] `department/technology/tech_cicd_production_checklist.md`
- [ ] `department/technology/tech_cloud_finops_gpu_quotas.md`
- [ ] `department/technology/tech_service_ownership_catalog.csv`

### B2. Human Resources (`department: "hr"`, `owner_id: "hr_mgr"`)
- [ ] `department/hr/hr_structured_interview_rubric.md`
- [ ] `department/hr/hr_compensation_bands_equity.pdf`
- [ ] `department/hr/hr_leave_escalation_medical_sop.md`
- [ ] `department/hr/hr_pip_employee_relations_guide.md`
- [ ] `department/hr/hr_visa_relocation_manual.txt`
- [ ] `department/hr/hr_compliance_training_matrix.csv`
- [ ] `department/hr/hr_attrition_exit_trends_summary.md`

### B3. Sales (`department: "sales"`, `owner_id: "sales_mgr"`)
- [ ] `department/sales/sales_meddpicc_enterprise_playbook.pdf`
- [ ] `department/sales/sales_discount_approval_matrix.md`
- [ ] `department/sales/sales_competitive_battlecards.txt`
- [ ] `department/sales/sales_partner_cosell_guide.md`
- [ ] `department/sales/sales_enterprise_objection_scripts.md`
- [ ] `department/sales/sales_territory_quotas.csv`
- [ ] `department/sales/sales_q4_renewal_pipeline.json`

### B4. Marketing (`department: "marketing"`, `owner_id: "mkt_mgr"`)
- [ ] `department/marketing/mkt_brand_voice_editorial_guide.md`
- [ ] `department/marketing/mkt_q4_paid_media_budget_plan.pdf`
- [ ] `department/marketing/mkt_product_launch_gtm_v3.md`
- [ ] `department/marketing/mkt_field_events_ops_sop.md`
- [ ] `department/marketing/mkt_case_study_approval_policy.txt`
- [ ] `department/marketing/mkt_campaign_utm_standards.csv`

### B5. Finance (`department: "finance"`, `owner_id: "fin_mgr"`)
- [ ] `department/finance/fin_month_quarter_close_runbook.md`
- [ ] `department/finance/fin_procurement_vendor_onboarding.pdf`
- [ ] `department/finance/fin_expense_audit_exceptions_sop.md`
- [ ] `department/finance/fin_asc606_revenue_recognition.md`
- [ ] `department/finance/fin_saas_unit_economics_model.txt`
- [ ] `department/finance/fin_cost_centers_2026.csv`
- [ ] `department/finance/fin_tax_jurisdictions.json`

### B6. Operations (`department: "operations"`, `owner_id: "ops_mgr"`)
- [ ] `department/operations/ops_vendor_sla_continuity_plan.md`
- [ ] `department/operations/ops_bcp_disaster_recovery_report.pdf`
- [ ] `department/operations/ops_hardware_logistics_sop.md`
- [ ] `department/operations/ops_workspace_capacity_expansion.md`
- [ ] `department/operations/ops_incident_handoff_playbook.txt`
- [ ] `department/operations/ops_sla_metrics_log.csv`

### B7. Product (`department: "product"`, `owner_id: "prod_mgr"`)
- [ ] `department/product/prod_2026_strategy_north_star.md`
- [ ] `department/product/prod_prd_multi_agent_orchestrator.pdf`
- [ ] `department/product/prod_buyer_research_synthesis_q3.txt`
- [ ] `department/product/prod_feature_flag_beta_policy.md`
- [ ] `department/product/prod_pricing_packaging_experiments.md`
- [ ] `department/product/prod_roadmap_backlog_matrix.csv`

### B8. Support (`department: "support"`, `owner_id: "support_mgr"`)
- [ ] `department/support/sup_tier1_tier2_escalation_runbook.md`
- [ ] `department/support/sup_sla_response_credits_matrix.pdf`
- [ ] `department/support/sup_known_bugs_workarounds_kb.txt`
- [ ] `department/support/sup_refund_billing_dispute_policy.md`
- [ ] `department/support/sup_enterprise_health_score_guide.md`
- [ ] `department/support/sup_ticket_macros_catalog.json`

### B9. Business (`department: "business"`, `owner_id: "biz_mgr"`)
- [ ] `department/business/biz_strategic_alliances_framework.md`
- [ ] `department/business/biz_market_entry_apac_dach.pdf`
- [ ] `department/business/biz_annual_okr_alignment_guide.md`
- [ ] `department/business/biz_joint_venture_governance.txt`
- [ ] `department/business/biz_partner_scorecard.csv`
- [ ] `department/business/biz_competitive_landscape_digest.md`

### B10. Legal (`department: "legal"`, `owner_id: "legal_mgr"`)
- [ ] `department/legal/legal_msa_fallback_clauses.pdf`
- [ ] `department/legal/legal_gdpr_soc2_dpa_guide.md`
- [ ] `department/legal/legal_ip_open_source_policy.md`
- [ ] `department/legal/legal_redline_escalation_playbook.txt`
- [ ] `department/legal/legal_ai_compliance_eu_hipaa.md`
- [ ] `department/legal/legal_contract_registry.json`

---

## Tier C — User-Level / Private Data (`access_level: "private"`)

- [ ] `private/alice/priv_alice_acme_deal_notes.md` (`department: "sales"`, `owner_id: "alice"`)
- [ ] `private/alice/priv_alice_commission_tracker.csv` (`department: "sales"`, `owner_id: "alice"`)
- [ ] `private/alice/priv_alice_northstar_discovery.txt` (`department: "sales"`, `owner_id: "alice"`)
- [ ] `private/bob/priv_bob_jwt_rotation_scratchpad.md` (`department: "technology"`, `owner_id: "bob"`)
- [ ] `private/bob/priv_bob_oncall_retrospective.txt` (`department: "technology"`, `owner_id: "bob"`)
- [x] `private/bob/priv_bob_qdrant_latency_notes.json` — Generated (`private`, `technology`, `bob`)
- [x] `private/bhargav/priv_bhargav_doye_personal_profile.md` — Generated (`private`, `general`, `bhargav`)
- [x] `private/himanshu/priv_himanshu_doye_personal_profile.md` — Generated (`private`, `executive`, `himanshu`)
- [ ] `private/carol/priv_carol_candidate_debrief_402.md` (`department: "hr"`, `owner_id: "carol"`)
- [ ] `private/carol/priv_carol_hr_weekly_1on1.txt` (`department: "hr"`, `owner_id: "carol"`)
- [ ] `private/dave/priv_dave_vendor_variance_notes.md` (`department: "finance"`, `owner_id: "dave"`)
- [ ] `private/dave/priv_dave_tax_cutoff_checklist.csv` (`department: "finance"`, `owner_id: "dave"`)
- [ ] `private/eve/priv_eve_launch_copy_drafts.md` (`department: "marketing"`, `owner_id: "eve"`)
- [ ] `private/eve/priv_eve_influencer_shortlist.csv` (`department: "marketing"`, `owner_id: "eve"`)
- [ ] `private/frank/priv_frank_ticket_8841_notes.txt` (`department: "support"`, `owner_id: "frank"`)
- [ ] `private/frank/priv_frank_shift_handoff_log.md` (`department: "support"`, `owner_id: "frank"`)
- [ ] `private/grace/priv_grace_globex_redlines.md` (`department: "legal"`, `owner_id: "grace"`)
- [ ] `private/henry/priv_henry_warehouse_audit_notes.txt` (`department: "operations"`, `owner_id: "henry"`)
- [ ] `private/iris/priv_iris_agent_eval_ideas.md` (`department: "product"`, `owner_id: "iris"`)
- [ ] `private/jack/priv_jack_partner_intro_notes.md` (`department: "business"`, `owner_id: "jack"`)
- [ ] `private/hr_mgr/priv_hr_mgr_succession_draft.md` (`department: "hr"`, `owner_id: "hr_mgr"`)
- [ ] `private/sales_mgr/priv_sales_mgr_coaching_1on1.md` (`department: "sales"`, `owner_id: "sales_mgr"`)
- [ ] `private/tech_mgr/priv_tech_mgr_perf_calibration.txt` (`department: "technology"`, `owner_id: "tech_mgr"`)
- [ ] `private/fin_mgr/priv_fin_mgr_audit_prep_notes.md` (`department: "finance"`, `owner_id: "fin_mgr"`)

---

## Tier D — Executive-Only Confidential Data (`access_level: "executive"`, `department: "executive"`, `owner_id: "ceo"` / `"cto"`)

- [ ] `executive/exec_project_horizon_valuation.pdf` (`owner_id: "ceo"`)
- [ ] `executive/exec_board_deck_q4_risk_register.md` (`owner_id: "ceo"`)
- [ ] `executive/exec_compensation_pool_2027.json` (`owner_id: "ceo"`)
- [ ] `executive/exec_org_restructuring_draft.md` (`owner_id: "ceo"`)
- [ ] `executive/exec_series_c_investor_memo.txt` (`owner_id: "ceo"`)
- [ ] `executive/exec_ciso_pen_test_findings.pdf` (`owner_id: "cto"`)
- [ ] `executive/exec_ceo_platform_spinout_memo.md` (`owner_id: "ceo"`)
- [ ] `executive/exec_litigation_settlement_brief.md` (`owner_id: "ceo"`)
- [ ] `executive/exec_key_person_succession_plan.md` (`owner_id: "ceo"`)
- [ ] `executive/exec_board_sensitivity_model.csv` (`owner_id: "ceo"`)
