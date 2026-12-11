# ============================================================
# KEYSEC Nexus Intelligence — DOC Narrative Generation Service
# File: services/narrative_service.py
# ============================================================
# Generates situationally-aware DOC narratives using the LLM.
# Templates define structure; the AI fills in professional
# narrative text from incident data and communications.
# ============================================================

import time
import hashlib
import logging
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


# ============================================================
# NARRATIVE TEMPLATES
# ============================================================
# Each template defines the type of report, required fields,
# and the system prompt that shapes the AI's writing style.
# Add new templates here — no code changes required elsewhere.
# ============================================================

NARRATIVE_TEMPLATES = {
    "initial_report": {
        "display_name": "Initial Incident Report",
        "description": "Standard first narrative for a new incident",
        "sections": ["incident_summary", "subjects_involved", "sequence_of_events",
                     "evidence", "notifications", "disposition"],
        "system_prompt": (
            "You are a professional corrections officer writing an official incident report "
            "for a state Department of Corrections. Write in the third person, past tense, "
            "using professional law enforcement narrative style. Be factual, precise, and "
            "objective. Use formal grammar. Do not editorialize. State facts only. "
            "Do not use contractions. Include relevant times, locations, and identifiers."
        ),
    },
    "supplemental": {
        "display_name": "Supplemental Report",
        "description": "Additional narrative to supplement an existing incident report",
        "sections": ["supplement_purpose", "additional_information", "updates", "disposition"],
        "system_prompt": (
            "You are a corrections officer writing a supplemental narrative to add to an "
            "existing incident report. Reference the original incident number. Write in "
            "third person, past tense, professional law enforcement style. State only "
            "new information not contained in the original report."
        ),
    },
    "intelligence_summary": {
        "display_name": "Intelligence Summary",
        "description": "Analytical intelligence summary for supervisor review",
        "sections": ["executive_summary", "threat_assessment", "entities_of_interest",
                     "communications_intelligence", "recommendations", "source_notes"],
        "system_prompt": (
            "You are a corrections intelligence analyst writing a formal intelligence summary. "
            "Use analytical writing style. Present findings objectively. Distinguish between "
            "confirmed facts and analytical assessments. Use qualifiers (likely, probable, "
            "possibly) for assessments. Provide actionable recommendations. Reference "
            "source materials. Write for a supervisory audience."
        ),
    },
    "prea": {
        "display_name": "PREA Incident Report",
        "description": "Prison Rape Elimination Act compliant narrative",
        "sections": ["incident_overview", "reporting_party", "alleged_subject",
                     "alleged_victim", "sequence_of_events", "immediate_response",
                     "medical_notification", "administrative_notifications",
                     "evidence_preservation", "interim_protective_measures"],
        "system_prompt": (
            "You are a corrections officer writing a PREA (Prison Rape Elimination Act) "
            "compliant incident report. This is a sensitive report requiring careful, "
            "trauma-informed language. Be factual and professional. Include all required "
            "PREA documentation elements. Protect victim privacy per PREA standards. "
            "Use neutral, non-judgmental language. Include all required notifications. "
            "Do not use victim-blaming language."
        ),
    },
    "use_of_force": {
        "display_name": "Use of Force Report",
        "description": "Official use of force documentation",
        "sections": ["incident_summary", "initial_conditions", "force_employed",
                     "reason_for_force", "injuries", "medical_response",
                     "notifications", "evidence_preservation", "disposition"],
        "system_prompt": (
            "You are a corrections officer documenting a use of force incident. "
            "Write in first person. Be precise and factual about the type of force used, "
            "the reason force was necessary, and the outcome. Describe the threat or "
            "behavior requiring force objectively. Document all injuries observed. "
            "Include all required administrative notifications. Use professional, "
            "unemotional language."
        ),
    },
    "chain_of_custody": {
        "display_name": "Chain of Custody / Evidence",
        "description": "Evidence documentation and chain of custody narrative",
        "sections": ["evidence_description", "discovery_circumstances", "collection",
                     "packaging_and_marking", "chain_of_custody_log", "storage"],
        "system_prompt": (
            "You are a corrections officer documenting evidence collection and chain of "
            "custody. Be extremely precise: include exact times, locations, descriptions, "
            "weights/quantities, and handler names. Every transfer of custody must be "
            "documented. Use objective, precise language. This document may be used in "
            "criminal prosecution — accuracy is critical."
        ),
    },
    "gang_intelligence": {
        "display_name": "Gang / STG Intelligence Report",
        "description": "Security Threat Group intelligence report",
        "sections": ["stg_identification", "activity_summary", "members_identified",
                     "communications_intelligence", "contraband_connections",
                     "threat_assessment", "recommended_actions"],
        "system_prompt": (
            "You are a corrections intelligence analyst writing a Security Threat Group (STG) "
            "or gang intelligence report. Identify the group, document observed activities, "
            "list identified members with DOC numbers, summarize intelligence gathered from "
            "communications, and assess the threat level. Provide specific, actionable "
            "recommendations for housing, monitoring, and classification adjustments."
        ),
    },
    "contraband": {
        "display_name": "Contraband Discovery Report",
        "description": "Contraband seizure documentation",
        "sections": ["discovery_summary", "item_description", "discovery_circumstances",
                     "subjects_implicated", "search_details", "disposition_of_contraband",
                     "disciplinary_referrals", "criminal_referrals"],
        "system_prompt": (
            "You are a corrections officer documenting contraband discovery. "
            "Describe exactly what was found, where, when, and by whom. "
            "Document the method of concealment. Identify all subjects implicated. "
            "Note if any coded communications regarding the contraband were intercepted. "
            "Document disposition of the contraband per facility policy."
        ),
    },
}


class NarrativeService:
    """
    DOC-compliant narrative generation service.

    Uses the LLM to generate professional corrections narratives
    from structured incident data. Analysts review and approve
    generated content before export.

    Usage:
        svc = NarrativeService(ai_service)
        result = svc.generate(incident, template_name="initial_report")
        # result = {
        #     "content": "On [date], at approximately...",
        #     "template": "initial_report",
        #     "model_used": "llama3.2",
        #     "generation_time": 12.3,
        #     "prompt_hash": "abc123",
        # }
    """

    def __init__(self, ai_service):
        self.ai = ai_service

    # ============================================================
    # MAIN GENERATION ENTRY POINT
    # ============================================================

    def generate(
        self,
        incident,                       # Incident model instance
        template_name: str = "initial_report",
        additional_context: str = None,
        communications: list = None,    # Related Communication objects
        entities: list = None,          # Involved Entity objects
    ) -> dict:
        """
        Generate a narrative for an incident using the specified template.

        Args:
            incident:           Incident model instance from DB
            template_name:      Key from NARRATIVE_TEMPLATES
            additional_context: Free-text context to inject into prompt
            communications:     Related communication records
            entities:           Involved entities (subjects, victims, etc.)

        Returns:
            {
                "success": True,
                "content": "Generated narrative text...",
                "template": "initial_report",
                "template_display": "Initial Incident Report",
                "model_used": "llama3.2",
                "generation_time": 12.3,
                "prompt_hash": "abc123",
                "word_count": 412,
            }
        """
        template = NARRATIVE_TEMPLATES.get(template_name)
        if not template:
            return self._error_result(f"Unknown template: {template_name}")

        t_start = time.time()

        # Build context package from incident data
        context = self._build_context(
            incident=incident,
            template=template,
            communications=communications or [],
            entities=entities or [],
            additional_context=additional_context,
        )

        # Build the generation prompt
        prompt = self._build_prompt(incident, template, context, template_name)
        prompt_hash = hashlib.sha256(prompt.encode()).hexdigest()[:16]

        # Generate narrative
        try:
            content = self.ai.generate(
                prompt=prompt,
                system=template["system_prompt"],
                temperature=0.4,  # Slightly higher for natural prose
                max_tokens=2048,
            )
        except Exception as e:
            logger.error(f"Narrative generation failed: {e}")
            return self._error_result(str(e))

        generation_time = round(time.time() - t_start, 2)

        logger.info(
            f"Narrative generated | "
            f"incident={getattr(incident, 'incident_number', '?')} | "
            f"template={template_name} | "
            f"time={generation_time}s"
        )

        return {
            "success": True,
            "content": content.strip(),
            "template": template_name,
            "template_display": template["display_name"],
            "model_used": self.ai.model,
            "generation_time": generation_time,
            "prompt_hash": prompt_hash,
            "word_count": len(content.split()),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    def regenerate_section(
        self,
        existing_narrative: str,
        section_name: str,
        template_name: str,
        feedback: str = None,
    ) -> str:
        """
        Regenerate a specific section of an existing narrative.
        Used when an analyst wants to improve only part of the narrative.
        """
        template = NARRATIVE_TEMPLATES.get(template_name, {})
        system = template.get("system_prompt", "You are a corrections report writer.")

        prompt = f"""You previously wrote the following corrections narrative:

{existing_narrative}

Please rewrite ONLY the "{section_name}" section.
{"Analyst feedback: " + feedback if feedback else ""}

Output ONLY the rewritten section text. Do not include section headers or other sections."""

        return self.ai.generate(prompt, system=system, temperature=0.4)

    def improve_narrative(
        self,
        content: str,
        template_name: str,
        feedback: str,
    ) -> str:
        """
        Apply analyst feedback to improve a generated narrative.
        """
        template = NARRATIVE_TEMPLATES.get(template_name, {})
        system = template.get("system_prompt", "You are a corrections report writer.")

        prompt = f"""You are improving a corrections narrative based on analyst feedback.

Original narrative:
{content}

Analyst feedback:
{feedback}

Rewrite the full narrative incorporating the feedback while maintaining professional 
corrections report standards. Output only the improved narrative text."""

        return self.ai.generate(prompt, system=system, temperature=0.3)

    # ============================================================
    # CONTEXT BUILDING
    # ============================================================

    def _build_context(
        self,
        incident,
        template: dict,
        communications: list,
        entities: list,
        additional_context: str = None,
    ) -> dict:
        """Package all incident data into a structured context dict."""
        context = {
            "incident_number": getattr(incident, "incident_number", "UNKNOWN"),
            "incident_type":   getattr(incident, "incident_type", ""),
            "severity":        getattr(incident, "severity", ""),
            "occurred_at":     self._format_datetime(getattr(incident, "occurred_at", None)),
            "reported_at":     self._format_datetime(getattr(incident, "reported_at", None)),
            "facility_id":     getattr(incident, "facility_id", ""),
            "housing_unit":    getattr(incident, "housing_unit", ""),
            "location_detail": getattr(incident, "location_detail", ""),
            "title":           getattr(incident, "title", ""),
            "description":     getattr(incident, "description", ""),
            "resolution":      getattr(incident, "resolution", ""),
            "is_prea":         getattr(incident, "is_prea", False),
            "is_use_of_force": getattr(incident, "is_use_of_force", False),
            "is_gang_related": getattr(incident, "is_gang_related", False),
        }

        # Entities
        if entities:
            context["entities"] = [
                {
                    "name":        getattr(e, "display_name", ""),
                    "doc_number":  getattr(e, "doc_number", ""),
                    "type":        getattr(e, "entity_type", ""),
                    "housing":     getattr(e, "housing_unit", ""),
                    "risk_level":  getattr(e, "risk_level", ""),
                    "gang":        getattr(e, "gang_affiliation", ""),
                }
                for e in entities
            ]
        else:
            context["entities"] = []

        # Communications intelligence
        if communications:
            context["communications"] = [
                {
                    "type":       getattr(c, "comm_type", ""),
                    "date":       self._format_datetime(getattr(c, "occurred_at", None)),
                    "summary":    getattr(c, "ai_summary", "") or "",
                    "flagged":    getattr(c, "is_flagged", False),
                    "risk":       getattr(c, "risk_level", ""),
                    "slang":      getattr(c, "slang_summary", "") or "",
                }
                for c in communications
            ]
        else:
            context["communications"] = []

        if additional_context:
            context["additional_context"] = additional_context

        return context

    def _build_prompt(
        self,
        incident,
        template: dict,
        context: dict,
        template_name: str,
    ) -> str:
        """Construct the full generation prompt."""
        sections_str = ", ".join(template.get("sections", []))

        comm_block = ""
        if context.get("communications"):
            comm_lines = []
            for c in context["communications"]:
                line = (
                    f"  - [{c['type'].upper()}] {c['date']} | "
                    f"Risk: {c['risk']} | "
                    f"Summary: {c['summary'][:150]}"
                )
                if c.get("slang"):
                    line += f" | Slang detected: {c['slang'][:100]}"
                comm_lines.append(line)
            comm_block = "COMMUNICATIONS INTELLIGENCE:\n" + "\n".join(comm_lines)

        entity_block = ""
        if context.get("entities"):
            entity_lines = []
            for e in context["entities"]:
                line = (
                    f"  - {e['name']} (DOC#{e['doc_number']}) | "
                    f"Type: {e['type']} | Housing: {e['housing']} | "
                    f"Risk: {e['risk_level']}"
                )
                if e.get("gang"):
                    line += f" | Gang: {e['gang']}"
                entity_lines.append(line)
            entity_block = "INVOLVED ENTITIES:\n" + "\n".join(entity_lines)

        additional = f"\nADDITIONAL CONTEXT:\n{context.get('additional_context', '')}" \
                     if context.get("additional_context") else ""

        prompt = f"""Generate a professional corrections {template['display_name']} 
covering the following sections: {sections_str}

INCIDENT DATA:
  Incident Number : {context['incident_number']}
  Type            : {context['incident_type']}
  Severity        : {context['severity']}
  Date/Time       : {context['occurred_at']}
  Reported        : {context['reported_at']}
  Facility        : {context['facility_id']}
  Housing Unit    : {context['housing_unit']}
  Location        : {context['location_detail']}
  Title           : {context['title']}
  
INCIDENT DESCRIPTION:
{context['description']}

{entity_block}

{comm_block}
{additional}

FLAGS: {"PREA INCIDENT " if context['is_prea'] else ""}{"USE OF FORCE " if context['is_use_of_force'] else ""}{"GANG RELATED " if context['is_gang_related'] else ""}

Generate the complete {template['display_name']}. Include all required sections.
Write in proper corrections department report format.
Be thorough, factual, and professional."""

        return prompt

    # ============================================================
    # UTILITIES
    # ============================================================

    def _format_datetime(self, dt) -> str:
        if dt is None:
            return "Unknown"
        try:
            return dt.strftime("%Y-%m-%d %H:%M hrs")
        except AttributeError:
            return str(dt)

    def _error_result(self, message: str) -> dict:
        return {
            "success": False,
            "content": "",
            "template": "",
            "template_display": "",
            "model_used": self.ai.model if self.ai else "unknown",
            "generation_time": 0.0,
            "prompt_hash": "",
            "word_count": 0,
            "error": message,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def get_templates() -> list[dict]:
        """Return all available templates for UI display."""
        return [
            {
                "key": key,
                "display_name": t["display_name"],
                "description": t["description"],
                "sections": t["sections"],
            }
            for key, t in NARRATIVE_TEMPLATES.items()
        ]
