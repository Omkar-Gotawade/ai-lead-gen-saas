"""Read-only campaign readiness checks used before campaign activation."""
from datetime import datetime
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.models.lead import Lead
from app.models.sequence_step import SequenceStep


def categorize_preflight_severity(severity: str) -> str:
    """Normalize finding severity into UI/API category."""
    if severity == "blocker":
        return "critical"
    if severity == "warning":
        return "warning"
    if severity == "pass":
        return "passed"
    return "not_checked"


def is_lead_sendable(lead: Lead, lead_score_eligibility: Optional[str] = None) -> bool:
    """Single source of truth for whether a lead is eligible to be enrolled/sent."""
    eligibility = lead_score_eligibility if lead_score_eligibility is not None else lead.send_eligibility
    return bool(
        getattr(lead, "email", None)
        and eligibility == "SENDABLE"
        and not getattr(lead, "do_not_contact", False)
        and not getattr(lead, "is_do_not_contact", False)
        and not getattr(lead, "unsubscribed_at", None)
        and not getattr(lead, "bounced_at", None)
        and not getattr(lead, "bounce_reason", None)
    )


def evaluate_campaign_preflight(
    campaign_id,
    steps: Iterable[SequenceStep],
    enrolled_leads: List[Tuple[object, Lead]],
    has_mailbox: bool,
    sending_behavior: Dict[str, float],
    sent_today: int,
    daily_limit: int,
    lead_score_eligibilities: Optional[Dict[object, str]] = None,
    dns_check: Optional[Dict[str, Any]] = None,
    org_quota: Optional[Dict[str, int]] = None,
    warmup_status: Optional[Dict[str, Any]] = None,
    quota_status: Optional[Dict[str, Any]] = None,
    campaign_is_active: bool = False,
) -> Dict:
    """Build actionable blockers and warnings from the campaign's current state."""
    ordered_steps = sorted(steps, key=lambda step: step.step_index)
    findings: List[Dict[str, Any]] = []

    def add(
        check: str,
        title: str,
        severity: str,
        message: str,
        action_label: str = "",
        action_path: str = "",
        category: Optional[str] = None,
    ) -> None:
        findings.append({
            "check": check,
            "title": title,
            "severity": severity,
            "category": category or categorize_preflight_severity(severity),
            "message": message,
            "action_label": action_label or None,
            "action_path": action_path or None,
        })

    if not ordered_steps:
        add(
            "sequence",
            "Sequence is missing",
            "blocker",
            "Add at least one sequence step before launching this campaign.",
            "Edit sequence",
            f"/campaigns/{campaign_id}",
        )
    else:
        indexes = [step.step_index for step in ordered_steps]
        if indexes != list(range(1, len(indexes) + 1)):
            add(
                "sequence_order",
                "Sequence order needs attention",
                "blocker",
                "Step numbers must start at 1 and be consecutive.",
                "Edit sequence",
                f"/campaigns/{campaign_id}",
            )

        invalid_delays = [step.step_index for step in ordered_steps if step.delay_days < 0]
        if invalid_delays:
            add(
                "sequence_timing",
                "Sequence timing is invalid",
                "blocker",
                "Wait delays cannot be negative. Update step(s): "
                + ", ".join(str(index) for index in invalid_delays)
                + ".",
                "Edit sequence",
                f"/campaigns/{campaign_id}",
            )

        supported_variables = {
            "first_name",
            "last_name",
            "company",
            "title",
            "email",
            "phone",
            "sender_name",
        }
        unresolved_variables = sorted({
            variable
            for step in ordered_steps
            for template in (step.subject_template or "", step.body_template or "")
            for variable in re.findall(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}", template)
            if variable.lower() not in supported_variables
        })
        if unresolved_variables:
            add(
                "template_variables",
                "Template contains unsupported variables",
                "blocker",
                "These placeholders will not be filled when sending: "
                + ", ".join(f"{{{{{variable}}}}}" for variable in unresolved_variables)
                + ". Remove them or use a supported contact variable.",
                "Edit sequence",
                f"/campaigns/{campaign_id}",
            )

        first_step = ordered_steps[0]
        first_valid = bool((first_step.subject_template or "").strip())
        if not first_step.use_ai_generation:
            first_valid = first_valid and bool((first_step.body_template or "").strip())
        elif not (first_step.product_description or "").strip():
            first_valid = False

        if not first_valid:
            message = (
                "Add a subject and a product description for AI generation, or provide a complete opening email."
                if first_step.use_ai_generation
                else "Add a subject and body to the opening email."
            )
            add(
                "opening_email",
                "Opening email is incomplete",
                "blocker",
                message,
                "Edit sequence",
                f"/campaigns/{campaign_id}",
            )
        elif first_step.use_ai_generation and not (first_step.body_template or "").strip():
            add(
                "ai_fallback",
                "AI fallback copy is empty",
                "warning",
                "If AI generation is unavailable, the opening email has no saved body to use as a fallback.",
                "Add fallback copy",
                f"/campaigns/{campaign_id}",
            )

        incomplete_followups = [
            step.step_index
            for step in ordered_steps[1:]
            if not (step.body_template or "").strip()
        ]
        if incomplete_followups:
            add(
                "followup_content",
                "Follow-up copy is incomplete",
                "blocker",
                "Add body copy to follow-up step(s): "
                + ", ".join(str(index) for index in incomplete_followups)
                + ".",
                "Edit sequence",
                f"/campaigns/{campaign_id}",
            )
        elif len(findings) == 0 or not any(f["check"] in {"sequence", "sequence_order", "opening_email", "followup_content"} for f in findings):
            add(
                "sequence",
                "Sequence is ready",
                "pass",
                f"{len(ordered_steps)} complete step(s) are configured.",
                "Review sequence",
                f"/campaigns/{campaign_id}",
            )

    enrolled_count = len(enrolled_leads)
    active_leads = [
        (campaign_lead, lead)
        for campaign_lead, lead in enrolled_leads
        if campaign_lead.status in {"pending", "queued", "in_progress"}
    ]
    lead_score_eligibilities = lead_score_eligibilities or {}
    sendable_count = sum(
        1
        for _, lead in active_leads
        if is_lead_sendable(lead, lead_score_eligibilities.get(lead.id))
    )
    unsubscribed_count = sum(1 for _, lead in active_leads if getattr(lead, "unsubscribed_at", None))
    dnc_count = sum(
        1 for _, lead in active_leads
        if getattr(lead, "do_not_contact", False) or getattr(lead, "is_do_not_contact", False)
    )
    bounced_count = sum(
        1 for _, lead in active_leads
        if getattr(lead, "bounced_at", None) or getattr(lead, "bounce_reason", None)
    )
    if enrolled_count == 0:
        add(
            "audience",
            "No contacts are enrolled",
            "blocker",
            "Enroll at least one eligible contact before launching. In Leads, select contacts and choose Add to Campaign.",
            "Add contacts",
            "/leads",
        )
    elif not active_leads:
        add(
            "audience",
            "No contacts are waiting to send",
            "blocker",
            "This campaign has no pending contacts. In Leads, select eligible contacts and choose Add to Campaign.",
            "Add contacts",
            "/leads",
        )
    elif sendable_count == 0:
        add(
            "audience_eligibility",
            "No enrolled contacts are eligible",
            "blocker",
            "All pending contacts are missing a sendable email, unsubscribed, marked do-not-contact, bounced, or require verification.",
            "Review contacts",
            "/leads",
        )
    elif sendable_count < len(active_leads):
        reasons = []
        if unsubscribed_count:
            reasons.append(f"{unsubscribed_count} unsubscribed")
        if dnc_count:
            reasons.append(f"{dnc_count} do-not-contact")
        if bounced_count:
            reasons.append(f"{bounced_count} bounced")
        reason_text = f" ({', '.join(reasons)})" if reasons else ""
        add(
            "audience_eligibility",
            "Some contacts will not be sent",
            "warning",
            f"{len(active_leads) - sendable_count} of {len(active_leads)} pending contacts are not currently eligible{reason_text}. "
            "Review the audience; worker-level protections will still skip unsafe contacts.",
            "Review contacts",
            "/leads",
        )
    else:
        add(
            "audience",
            "Audience is ready",
            "pass",
            f"All {sendable_count} pending contacts are currently eligible to send.",
            "Review contacts",
            "/leads",
        )

    if not has_mailbox:
        add(
            "mailbox",
            "Sending mailbox is not connected",
            "blocker",
            "Connect a mailbox before launching an email campaign.",
            "Connect mailbox",
            "/mailboxes",
        )
    else:
        add(
            "mailbox",
            "Mailbox is connected",
            "pass",
            "A mailbox is configured for this account.",
            "Manage mailbox",
            "/mailboxes",
        )

        # Sender DNS authentication (SPF, DKIM, DMARC) when evaluated
        if dns_check is not None:
            if dns_check.get("error"):
                add(
                    "dns_authentication",
                    "Domain authentication could not be verified",
                    "warning",
                    "DNS lookup for SPF, DKIM, and DMARC was unavailable. Verify your sending domain before scaling volume.",
                    "Verify DNS",
                    "/deliverability",
                    category="not_checked",
                )
            else:
                spf_ok = bool(dns_check.get("spf", {}).get("exists") and dns_check.get("spf", {}).get("valid"))
                dkim_ok = bool(dns_check.get("dkim", {}).get("exists"))
                dmarc_ok = bool(dns_check.get("dmarc", {}).get("exists") and dns_check.get("dmarc", {}).get("valid"))
                missing_protocols = [
                    label
                    for label, ok in (("SPF", spf_ok), ("DKIM", dkim_ok), ("DMARC", dmarc_ok))
                    if not ok
                ]
                if missing_protocols:
                    add(
                        "dns_authentication",
                        "Domain authentication needs attention",
                        "warning",
                        f"Missing or invalid DNS record(s) for {dns_check.get('domain', 'sender domain')}: {', '.join(missing_protocols)}.",
                        "Review DNS",
                        "/deliverability",
                    )
                else:
                    add(
                        "dns_authentication",
                        "Domain authentication verified",
                        "pass",
                        f"SPF, DKIM, and DMARC records are valid for {dns_check.get('domain', 'sender domain')}.",
                        "Review DNS",
                        "/deliverability",
                    )

    bounce_rate = sending_behavior.get("bounce_rate", 0.0)
    spam_rate = sending_behavior.get("spam_rate", 0.0)
    if bounce_rate > 0.02 or spam_rate > 0.003:
        risks = []
        if bounce_rate > 0.02:
            risks.append(f"bounce rate is {bounce_rate:.1%} (worker pause threshold: 2%)")
        if spam_rate > 0.003:
            risks.append(f"spam complaint rate is {spam_rate:.1%} (worker pause threshold: 0.3%)")
        add(
            "deliverability",
            "Recent sending risk is above the safety threshold",
            "blocker",
            "The campaign worker will pause sending because the " + " and ".join(risks) + ".",
            "Review deliverability",
            "/deliverability",
        )
    elif sending_behavior.get("total_sent", 0) == 0:
        add(
            "deliverability",
            "No sending history yet",
            "warning",
            "There is not enough account history to assess bounce or complaint rates. Start conservatively and monitor delivery.",
            "Review deliverability",
            "/deliverability",
        )
    else:
        add(
            "deliverability",
            "Recent sending behavior is within worker thresholds",
            "pass",
            f"Recent bounce rate: {bounce_rate:.1%}; spam complaint rate: {spam_rate:.1%}.",
            "Review deliverability",
            "/deliverability",
        )

    if org_quota is not None:
        q_limit = org_quota.get("limit", 0)
        q_used = org_quota.get("used", 0)
        if q_limit > 0 and q_used >= q_limit:
            add(
                "org_quota",
                "Organization email quota reached",
                "blocker",
                f"Organization quota is exhausted ({q_used} / {q_limit} emails sent in the current period).",
                "Review limits",
                "/deliverability",
            )

    if warmup_status is not None:
        w_limit = warmup_status.get("daily_limit", 0)
        w_used = warmup_status.get("emails_sent_today", 0)
        if w_limit > 0 and w_used >= w_limit:
            add(
                "warmup_limit",
                "Domain warmup daily limit reached",
                "warning",
                f"Warmup domain {warmup_status.get('domain', '')} reached {w_used} / {w_limit} sends today.",
                "Review warmup",
                "/deliverability",
            )

    if daily_limit > 0 and sent_today >= daily_limit:
        add(
            "daily_limit",
            "Daily sending limit has been reached",
            "warning",
            f"{sent_today} of {daily_limit} allowed emails have been sent today. Remaining sends will be deferred to the next UTC day.",
            "Review sending limits",
            "/deliverability",
        )
    elif daily_limit > 0 and sendable_count > max(0, daily_limit - sent_today):
        remaining = max(0, daily_limit - sent_today)
        add(
            "daily_limit",
            "Campaign exceeds today's remaining send capacity",
            "warning",
            f"{sendable_count} sendable contacts exceed today's remaining safe-mode capacity ({remaining} of {daily_limit}). Extra sends will roll to future days.",
            "Review sending limits",
            "/deliverability",
        )

    if quota_status is not None:
        max_campaigns = quota_status.get("max_active_campaigns", 0)
        active_campaigns = quota_status.get("active_campaigns", 0)
        if not campaign_is_active and max_campaigns > 0 and active_campaigns >= max_campaigns:
            add(
                "active_campaign_quota",
                "Active campaign limit reached",
                "blocker",
                f"Active campaign limit reached ({active_campaigns} / {max_campaigns}). Pause or complete an active campaign before launching.",
                "Manage campaigns",
                "/campaigns",
            )

        max_steps = quota_status.get("max_sequence_steps", 0)
        if max_steps > 0 and len(ordered_steps) > max_steps:
            add(
                "sequence_step_quota",
                "Sequence step limit exceeded",
                "blocker",
                f"Campaign has {len(ordered_steps)} steps, which exceeds the configured limit of {max_steps} steps.",
                "Edit sequence",
                f"/campaigns/{campaign_id}",
            )

    blocker_count = sum(1 for finding in findings if finding["severity"] == "blocker")
    warning_count = sum(1 for finding in findings if finding["severity"] == "warning")
    return {
        "campaign_id": str(campaign_id),
        "ready": blocker_count == 0,
        "blocker_count": blocker_count,
        "warning_count": warning_count,
        "enrolled_count": enrolled_count,
        "sendable_count": sendable_count,
        "checked_at": datetime.utcnow().isoformat() + "Z",
        "quotas": quota_status,
        "findings": findings,
    }
