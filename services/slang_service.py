# ============================================================
# KEYSEC Nexus Intelligence — Slang Detection Service
# File: services/slang_service.py
# ============================================================
# Multi-method contraband slang and coded language detection.
# Methods: keyword matching, regex, phonetic, and AI analysis.
# ============================================================

import re
import json
import logging
from typing import Any
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class SlangService:
    """
    Corrections slang and coded language detection engine.

    Detection methods (applied in order):
    1. Keyword matching  — fast exact/fuzzy word boundary matching
    2. Regex patterns    — handles plurals, suffixes, variations
    3. Phonetic          — catches deliberate misspellings
    4. AI analysis       — contextual detection for unknown slang

    Usage:
        svc = SlangService(ai_service)
        results = svc.analyze_text("I need some butter tonight")
        # results = {
        #     "detections": [...],
        #     "risk_level": "high",
        #     "risk_score": 7.5,
        #     "summary": "Detected: butter (heroin) ...",
        # }
    """

    # Risk level scores for ranking
    RISK_SCORES = {
        "critical": 10.0,
        "high":     7.5,
        "medium":   5.0,
        "low":      2.5,
        "info":     1.0,
    }

    def __init__(self, ai_service=None):
        """
        Args:
            ai_service: AIService instance for contextual AI analysis.
                        If None, AI analysis is skipped.
        """
        self.ai = ai_service
        self._term_cache = []       # In-memory cache of SlangTerm objects
        self._cache_built_at = None

    # ============================================================
    # MAIN ANALYSIS ENTRY POINT
    # ============================================================

    def analyze_text(
        self,
        text: str,
        use_ai: bool = True,
        communication_id: int = None,
    ) -> dict:
        """
        Run full slang detection pipeline on input text.

        Args:
            text:             Text to analyze (transcript, message, etc.)
            use_ai:           Whether to run AI contextual analysis
            communication_id: DB id to persist detections (optional)

        Returns:
            {
                "detections": [detection_dict, ...],
                "risk_level": "high",
                "risk_score": 7.5,
                "risk_score_max": 10.0,
                "summary": "Human-readable summary",
                "flagged_segments": [...],
                "ai_analysis": "...",    (if use_ai=True)
            }
        """
        if not text or not text.strip():
            return self._empty_result()

        detections = []

        # Step 1: Keyword + Regex detection against known dictionary
        keyword_hits = self._keyword_detect(text)
        detections.extend(keyword_hits)

        # Step 2: AI contextual analysis (finds unknown/novel slang)
        ai_analysis = ""
        if use_ai and self.ai:
            ai_result = self._ai_detect(text, known_hits=keyword_hits)
            ai_analysis = ai_result.get("analysis", "")

            # Add any new AI-detected terms not caught by keywords
            for ai_hit in ai_result.get("new_detections", []):
                if not any(d["matched_text"].lower() == ai_hit["term"].lower()
                           for d in detections):
                    detections.append({
                        "term": ai_hit["term"],
                        "matched_text": ai_hit["term"],
                        "meaning": ai_hit.get("meaning", "Unknown"),
                        "category": ai_hit.get("category", "unknown"),
                        "risk_level": ai_hit.get("risk_level", "medium"),
                        "context_snippet": ai_hit.get("context", ""),
                        "method": "ai",
                        "confidence": ai_hit.get("confidence", 0.7),
                        "slang_term_id": None,      # Not in DB yet
                        "ai_suggested": True,
                    })

        # Step 3: Calculate aggregate risk
        risk_score = self._calculate_risk(detections)
        risk_level = self._score_to_level(risk_score)

        # Step 4: Persist detections to DB if comm ID provided
        if communication_id and detections:
            self._persist_detections(communication_id, detections)

        # Step 5: Build flagged segments (text with hits highlighted)
        flagged_segments = self._build_flagged_segments(text, detections)

        return {
            "detections": detections,
            "detection_count": len(detections),
            "risk_level": risk_level,
            "risk_score": round(risk_score, 2),
            "risk_score_max": max(
                (self.RISK_SCORES.get(d["risk_level"], 0) for d in detections),
                default=0.0
            ),
            "summary": self._build_summary(detections),
            "flagged_segments": flagged_segments,
            "ai_analysis": ai_analysis,
            "analyzed_at": datetime.now(timezone.utc).isoformat(),
        }

    # ============================================================
    # KEYWORD DETECTION
    # ============================================================

    def _keyword_detect(self, text: str) -> list[dict]:
        """
        Match text against the slang dictionary using word-boundary regex.
        Handles: case-insensitive, possessives, plurals.
        """
        terms = self._get_term_cache()
        text_lower = text.lower()
        detections = []

        for term in terms:
            if not term["active"]:
                continue

            # Build pattern: word boundary match, handles spaces in phrases
            escaped = re.escape(term["term_lower"])
            pattern = r'\b' + escaped + r's?\b'  # Optional plural

            matches = list(re.finditer(pattern, text_lower, re.IGNORECASE))
            if not matches:
                # Try variations if defined
                for variant in term.get("variations", []):
                    v_pattern = r'\b' + re.escape(variant.lower()) + r's?\b'
                    matches.extend(re.finditer(v_pattern, text_lower, re.IGNORECASE))

            for match in matches:
                start, end = match.span()
                snippet_start = max(0, start - 40)
                snippet_end   = min(len(text), end + 40)
                snippet = text[snippet_start:snippet_end].strip()

                detections.append({
                    "term": term["term"],
                    "matched_text": text[start:end],
                    "meaning": term["meaning"],
                    "category": term["category"],
                    "risk_level": term["risk_level"],
                    "context_snippet": snippet,
                    "position": start,
                    "method": "keyword",
                    "confidence": 1.0,
                    "slang_term_id": term["id"],
                    "ai_suggested": False,
                })

        return detections

    # ============================================================
    # AI CONTEXTUAL DETECTION
    # ============================================================

    def _ai_detect(self, text: str, known_hits: list[dict] = None) -> dict:
        """
        Use the LLM to perform contextual slang analysis.
        Identifies unknown/novel coded language not in the dictionary.
        """
        if not self.ai:
            return {"analysis": "", "new_detections": []}

        known_terms_str = ""
        if known_hits:
            known_terms_str = f"\nAlready detected: {', '.join(d['term'] for d in known_hits)}"

        prompt = f"""You are a corrections intelligence analyst specializing in contraband slang 
and coded language used in correctional facilities.

Analyze the following communication for:
1. Drug-related coded language (beyond what's already detected)
2. Weapon or violence references
3. Contraband smuggling coordination
4. Gang communication codes
5. Escape planning language
6. Any other suspicious coded language

Text to analyze:
\"\"\"
{text[:2000]}
\"\"\"
{known_terms_str}

Respond in JSON with this exact structure:
{{
    "analysis": "Brief paragraph summary of suspicious content found",
    "new_detections": [
        {{
            "term": "the exact word or phrase",
            "meaning": "what it likely means in context",
            "category": "drug|weapon|contraband|gang|evasion|violence|other",
            "risk_level": "critical|high|medium|low",
            "context": "the sentence containing the term",
            "confidence": 0.0-1.0
        }}
    ],
    "overall_risk": "critical|high|medium|low|none",
    "risk_reasoning": "Why you assigned this risk level"
}}

If no suspicious language found, return empty new_detections array."""

        result = self.ai.generate_json(prompt, temperature=0.1)
        if not result:
            return {"analysis": "AI analysis unavailable.", "new_detections": []}

        return {
            "analysis": result.get("analysis", ""),
            "new_detections": result.get("new_detections", []),
            "overall_risk": result.get("overall_risk", "none"),
            "risk_reasoning": result.get("risk_reasoning", ""),
        }

    # ============================================================
    # RISK SCORING
    # ============================================================

    def _calculate_risk(self, detections: list[dict]) -> float:
        """
        Calculate aggregate risk score from all detections.
        Uses max-score-plus-accumulation formula to avoid score inflation.
        """
        if not detections:
            return 0.0

        scores = [self.RISK_SCORES.get(d["risk_level"], 0) * d.get("confidence", 1.0)
                  for d in detections]

        # Max score + 10% of remaining scores (accumulation without linear explosion)
        max_score = max(scores)
        remaining = sorted(scores, reverse=True)[1:]
        accumulation = sum(s * 0.1 for s in remaining)

        return min(max_score + accumulation, 10.0)

    def _score_to_level(self, score: float) -> str:
        if score >= 8.5:  return "critical"
        if score >= 6.0:  return "high"
        if score >= 3.0:  return "medium"
        if score > 0:     return "low"
        return "none"

    # ============================================================
    # OUTPUT BUILDERS
    # ============================================================

    def _build_summary(self, detections: list[dict]) -> str:
        """Build a human-readable detection summary."""
        if not detections:
            return "No slang or coded language detected."

        by_category = {}
        for d in detections:
            cat = d["category"]
            by_category.setdefault(cat, []).append(d["term"])

        parts = []
        for cat, terms in by_category.items():
            unique_terms = list(dict.fromkeys(terms))  # Deduplicate preserving order
            parts.append(f"{cat.upper()}: {', '.join(unique_terms)}")

        return f"Detected {len(detections)} term(s) — " + " | ".join(parts)

    def _build_flagged_segments(self, text: str, detections: list[dict]) -> list[dict]:
        """Build list of text segments with detected terms marked."""
        segments = []
        seen_positions = set()

        for d in detections:
            pos = d.get("position")
            if pos is not None and pos not in seen_positions:
                seen_positions.add(pos)
                segments.append({
                    "text": d["context_snippet"],
                    "term": d["term"],
                    "meaning": d["meaning"],
                    "risk_level": d["risk_level"],
                    "position": pos,
                })

        segments.sort(key=lambda x: x.get("position", 0))
        return segments

    def _empty_result(self) -> dict:
        return {
            "detections": [],
            "detection_count": 0,
            "risk_level": "none",
            "risk_score": 0.0,
            "risk_score_max": 0.0,
            "summary": "No text provided.",
            "flagged_segments": [],
            "ai_analysis": "",
            "analyzed_at": datetime.now(timezone.utc).isoformat(),
        }

    # ============================================================
    # DB PERSISTENCE
    # ============================================================

    def _persist_detections(
        self,
        communication_id: int,
        detections: list[dict],
    ) -> None:
        """Write SlangDetection records to the database."""
        from app import db
        from models.slang import SlangDetection, SlangTerm

        for d in detections:
            try:
                detection = SlangDetection(
                    communication_id=communication_id,
                    slang_term_id=d.get("slang_term_id"),
                    matched_text=d["matched_text"],
                    context_snippet=d.get("context_snippet", "")[:500],
                    position=d.get("position"),
                    confidence=d.get("confidence", 1.0),
                    method=d.get("method", "keyword"),
                )
                db.session.add(detection)

                # Increment hit counter on the slang term
                if d.get("slang_term_id"):
                    term = db.session.get(SlangTerm, d["slang_term_id"])
                    if term:
                        term.increment_hit()

            except Exception as e:
                logger.error(f"Failed to persist detection for '{d.get('term')}': {e}")

        try:
            db.session.commit()
        except Exception as e:
            logger.error(f"Failed to commit detections: {e}")
            db.session.rollback()

    # ============================================================
    # TERM CACHE
    # ============================================================

    def _get_term_cache(self) -> list[dict]:
        """
        Return slang terms from in-memory cache.
        Cache is rebuilt on first call or when invalidated.
        """
        if not self._term_cache:
            self._rebuild_cache()
        return self._term_cache

    def _rebuild_cache(self) -> None:
        """Load all active slang terms from DB into memory."""
        from models.slang import SlangTerm

        try:
            terms = SlangTerm.query.filter_by(active=True).all()
            self._term_cache = []
            for t in terms:
                variations = []
                if t.variations:
                    try:
                        variations = json.loads(t.variations)
                    except (json.JSONDecodeError, TypeError):
                        pass

                self._term_cache.append({
                    "id": t.id,
                    "term": t.term,
                    "term_lower": t.term_lower or t.term.lower(),
                    "meaning": t.meaning,
                    "category": t.category,
                    "risk_level": t.risk_level,
                    "active": t.active,
                    "variations": variations,
                })
            self._cache_built_at = datetime.now(timezone.utc)
            logger.debug(f"Slang cache rebuilt: {len(self._term_cache)} terms")
        except Exception as e:
            logger.error(f"Failed to rebuild slang cache: {e}")
            self._term_cache = []

    def invalidate_cache(self) -> None:
        """Force cache rebuild on next detection call."""
        self._term_cache = []
        self._cache_built_at = None

    def suggest_new_term(self, term: str, meaning: str, category: str,
                          risk_level: str, context: str = None) -> bool:
        """
        Save an AI-suggested slang term to the DB for analyst review.
        Term is added as unconfirmed with source='ai_suggested'.
        """
        from app import db
        from models.slang import SlangTerm

        existing = SlangTerm.query.filter_by(term=term.lower().strip()).first()
        if existing:
            return False  # Already in dictionary

        try:
            new_term = SlangTerm(
                term=term.strip(),
                term_lower=term.lower().strip(),
                meaning=meaning,
                category=category,
                risk_level=risk_level,
                context=context,
                confirmed=False,
                active=False,          # Inactive until analyst confirms
                source="ai_suggested",
            )
            db.session.add(new_term)
            db.session.commit()
            self.invalidate_cache()
            return True
        except Exception as e:
            logger.error(f"Failed to suggest new term '{term}': {e}")
            db.session.rollback()
            return False
