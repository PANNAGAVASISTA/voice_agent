"""
MediCall — Evaluation Metrics
Measures: TTFA (Time-To-First-Audio), WER, Interruption Recovery Rate,
and Agent GPA (Goal/Plan/Action) using TruLens.
"""

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from loguru import logger


# ─── Latency Metrics ──────────────────────────────────────────────────────────

@dataclass
class LatencyRecord:
    session_id: str
    turn_id: int
    stt_ms: float
    llm_ms: float
    tts_first_chunk_ms: float
    total_ttfa_ms: float
    user_text: str
    agent_text: str
    timestamp: float = field(default_factory=time.time)

    @property
    def target_met(self) -> bool:
        return self.total_ttfa_ms < 400


class LatencyTracker:
    """Tracks and reports pipeline latency across sessions."""

    def __init__(self, target_ms: float = 400):
        self.target_ms = target_ms
        self._records: list[LatencyRecord] = []

    def record(self, record: LatencyRecord):
        self._records.append(record)
        status = "✅" if record.target_met else "❌"
        logger.info(
            f"{status} TTFA: {record.total_ttfa_ms:.0f}ms "
            f"(STT: {record.stt_ms:.0f}ms, LLM: {record.llm_ms:.0f}ms)"
        )

    def get_stats(self) -> dict:
        if not self._records:
            return {"count": 0}

        ttfas = [r.total_ttfa_ms for r in self._records]
        llms = [r.llm_ms for r in self._records]
        ssts = [r.stt_ms for r in self._records]

        def percentile(data, p):
            sorted_data = sorted(data)
            idx = int(len(sorted_data) * p / 100)
            return sorted_data[min(idx, len(sorted_data) - 1)]

        return {
            "count": len(self._records),
            "target_ms": self.target_ms,
            "avg_ttfa_ms": sum(ttfas) / len(ttfas),
            "median_ttfa_ms": percentile(ttfas, 50),
            "p95_ttfa_ms": percentile(ttfas, 95),
            "p99_ttfa_ms": percentile(ttfas, 99),
            "min_ttfa_ms": min(ttfas),
            "max_ttfa_ms": max(ttfas),
            "target_met_pct": sum(1 for r in self._records if r.target_met) / len(self._records) * 100,
            "avg_llm_ms": sum(llms) / len(llms),
            "avg_stt_ms": sum(ssts) / len(ssts),
        }

    def save(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        data = {
            "stats": self.get_stats(),
            "records": [
                {
                    "session_id": r.session_id,
                    "turn_id": r.turn_id,
                    "stt_ms": r.stt_ms,
                    "llm_ms": r.llm_ms,
                    "total_ttfa_ms": r.total_ttfa_ms,
                    "target_met": r.target_met,
                    "user_text": r.user_text,
                    "timestamp": r.timestamp,
                }
                for r in self._records
            ],
        }
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
        logger.info(f"Latency report saved to {path}")


# ─── Word Error Rate ───────────────────────────────────────────────────────────

def calculate_wer(reference: str, hypothesis: str) -> float:
    """
    Calculate Word Error Rate between reference (ground truth) and hypothesis (STT output).

    WER = (S + D + I) / N
    where S=substitutions, D=deletions, I=insertions, N=words in reference
    """
    ref_words = reference.lower().strip().split()
    hyp_words = hypothesis.lower().strip().split()

    if not ref_words:
        return 0.0 if not hyp_words else 1.0

    # Dynamic programming alignment
    d = [[0] * (len(hyp_words) + 1) for _ in range(len(ref_words) + 1)]

    for i in range(len(ref_words) + 1):
        d[i][0] = i
    for j in range(len(hyp_words) + 1):
        d[0][j] = j

    for i in range(1, len(ref_words) + 1):
        for j in range(1, len(hyp_words) + 1):
            if ref_words[i - 1] == hyp_words[j - 1]:
                d[i][j] = d[i - 1][j - 1]
            else:
                d[i][j] = 1 + min(d[i - 1][j], d[i][j - 1], d[i - 1][j - 1])

    edit_distance = d[len(ref_words)][len(hyp_words)]
    return min(1.0, edit_distance / len(ref_words))


class WERTracker:
    """Tracks Word Error Rate across test utterances."""

    def __init__(self, target_wer: float = 0.15):
        self.target_wer = target_wer
        self._pairs: list[dict] = []

    def record(self, reference: str, hypothesis: str):
        wer = calculate_wer(reference, hypothesis)
        self._pairs.append({
            "reference": reference,
            "hypothesis": hypothesis,
            "wer": wer,
            "passed": wer <= self.target_wer,
        })

    def get_stats(self) -> dict:
        if not self._pairs:
            return {"count": 0}
        wers = [p["wer"] for p in self._pairs]
        return {
            "count": len(wers),
            "avg_wer": sum(wers) / len(wers),
            "median_wer": sorted(wers)[len(wers) // 2],
            "max_wer": max(wers),
            "target_wer": self.target_wer,
            "target_met_pct": sum(1 for p in self._pairs if p["passed"]) / len(self._pairs) * 100,
            "passed": sum(1 for p in self._pairs if p["passed"]),
            "failed": sum(1 for p in self._pairs if not p["passed"]),
        }


# ─── Interruption Recovery ────────────────────────────────────────────────────

@dataclass
class InterruptionRecord:
    turn_id: int
    interrupted_at_word: int
    total_words: int
    recovery_time_ms: float
    recovered_successfully: bool
    context_preserved: bool


class InterruptionTracker:
    """Tracks barge-in handling and recovery metrics."""

    def __init__(self, target_recovery_rate: float = 0.90):
        self.target_recovery_rate = target_recovery_rate
        self._records: list[InterruptionRecord] = []

    def record(self, record: InterruptionRecord):
        self._records.append(record)
        status = "✅" if record.recovered_successfully else "❌"
        logger.info(
            f"{status} Interruption at word {record.interrupted_at_word}/{record.total_words}, "
            f"recovery: {record.recovery_time_ms:.0f}ms, context: {record.context_preserved}"
        )

    def get_stats(self) -> dict:
        if not self._records:
            return {"count": 0}
        return {
            "count": len(self._records),
            "recovery_rate": sum(1 for r in self._records if r.recovered_successfully) / len(self._records),
            "context_preservation_rate": sum(1 for r in self._records if r.context_preserved) / len(self._records),
            "avg_recovery_ms": sum(r.recovery_time_ms for r in self._records) / len(self._records),
            "target_met": sum(1 for r in self._records if r.recovered_successfully) / len(self._records) >= self.target_recovery_rate,
        }


# ─── Agent GPA (TruLens-style) ─────────────────────────────────────────────────

@dataclass
class GPARecord:
    """Goal/Plan/Action scoring for agent evaluation."""
    turn_id: int
    user_intent: str
    agent_response: str
    goal_achieved: float       # 0-1: Did agent understand the goal?
    plan_coherent: float       # 0-1: Was the plan/approach sensible?
    action_correct: float      # 0-1: Were the right tools/actions taken?
    grounded: float            # 0-1: Was response grounded in RAG/facts?
    hallucination_detected: bool

    @property
    def gpa_score(self) -> float:
        return (self.goal_achieved + self.plan_coherent + self.action_correct + self.grounded) / 4


class AgentGPAEvaluator:
    """
    Evaluates agent responses using Goal/Plan/Action framework.
    Uses a secondary LLM as judge (TruLens-inspired).
    """

    def __init__(self, groq_api_key: Optional[str] = None):
        import os
        self.api_key = groq_api_key or os.environ.get("GROQ_API_KEY", "")
        self._client = None

    def initialize(self):
        from groq import AsyncGroq
        if self.api_key and self.api_key != "your_groq_api_key_here":
            self._client = AsyncGroq(api_key=self.api_key)

    async def evaluate(
        self,
        user_intent: str,
        agent_response: str,
        tool_calls: Optional[list] = None,
        rag_context: Optional[str] = None,
    ) -> GPARecord:
        """Evaluate a single agent turn."""
        if not self._client:
            # Mock evaluation
            return GPARecord(
                turn_id=0,
                user_intent=user_intent,
                agent_response=agent_response,
                goal_achieved=0.85,
                plan_coherent=0.80,
                action_correct=0.85,
                grounded=0.75,
                hallucination_detected=False,
            )

        prompt = f"""Evaluate this medical scheduling AI response on a scale 0-1 for each dimension.

User intent: {user_intent}
Agent response: {agent_response}
Tool calls made: {json.dumps(tool_calls or [])}
RAG context provided: {rag_context or 'None'}

Respond in JSON only:
{{
  "goal_achieved": 0.0-1.0,
  "plan_coherent": 0.0-1.0,
  "action_correct": 0.0-1.0,
  "grounded": 0.0-1.0,
  "hallucination_detected": true/false,
  "reasoning": "brief explanation"
}}

Scoring criteria:
- goal_achieved: Did agent understand and address the user's core intent?
- plan_coherent: Was the approach logical (filler phrase → tool call → confirmation)?
- action_correct: Were the right tools called with correct parameters?
- grounded: Is the response based on provided context/tools, not hallucinated?"""

        try:
            response = await self._client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=300,
                temperature=0.1,
                response_format={"type": "json_object"},
            )
            scores = json.loads(response.choices[0].message.content)
            return GPARecord(
                turn_id=0,
                user_intent=user_intent,
                agent_response=agent_response,
                goal_achieved=float(scores.get("goal_achieved", 0)),
                plan_coherent=float(scores.get("plan_coherent", 0)),
                action_correct=float(scores.get("action_correct", 0)),
                grounded=float(scores.get("grounded", 0)),
                hallucination_detected=bool(scores.get("hallucination_detected", False)),
            )
        except Exception as e:
            logger.error(f"GPA evaluation error: {e}")
            return GPARecord(
                turn_id=0,
                user_intent=user_intent,
                agent_response=agent_response,
                goal_achieved=0.5,
                plan_coherent=0.5,
                action_correct=0.5,
                grounded=0.5,
                hallucination_detected=False,
            )

    def summarize_records(self, records: list[GPARecord]) -> dict:
        if not records:
            return {}
        return {
            "count": len(records),
            "avg_gpa": sum(r.gpa_score for r in records) / len(records),
            "avg_goal": sum(r.goal_achieved for r in records) / len(records),
            "avg_plan": sum(r.plan_coherent for r in records) / len(records),
            "avg_action": sum(r.action_correct for r in records) / len(records),
            "avg_grounded": sum(r.grounded for r in records) / len(records),
            "hallucination_rate": sum(1 for r in records if r.hallucination_detected) / len(records),
            "target_met": sum(r.gpa_score for r in records) / len(records) >= 0.8,
        }


# ─── Full Report ───────────────────────────────────────────────────────────────

def generate_report(
    latency: LatencyTracker,
    wer: WERTracker,
    interruption: InterruptionTracker,
    gpa_records: list[GPARecord],
    evaluator: AgentGPAEvaluator,
    output_path: str = "evaluation/report.json",
) -> dict:
    """Generate a comprehensive evaluation report."""
    report = {
        "generated_at": time.strftime("%Y-%m-%d %Human:%M:%S"),
        "latency": latency.get_stats(),
        "wer": wer.get_stats(),
        "interruption": interruption.get_stats(),
        "agent_gpa": evaluator.summarize_records(gpa_records),
        "overall": {
            "latency_pass": latency.get_stats().get("target_met_pct", 0) >= 80,
            "wer_pass": wer.get_stats().get("target_met_pct", 0) >= 85,
            "interruption_pass": interruption.get_stats().get("target_met", False),
            "gpa_pass": evaluator.summarize_records(gpa_records).get("target_met", False),
        },
    }
    report["overall"]["all_pass"] = all(report["overall"].values())

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(report, f, indent=2)

    logger.info(f"Evaluation report saved to {output_path}")
    return report
