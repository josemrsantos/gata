from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from llm.base import LLMProvider


@dataclass
class Headline:
    title: str
    abstract: str
    source: str
    published_at: str
    social_score: float


@dataclass
class NewsSource:
    # Exactly one of country or sources must be set; they are mutually exclusive
    # in the NewsAPI.org API.
    country: str = ""  # ISO 3166-1 alpha-2 code, e.g. "us"
    sources: str = ""  # comma-separated NewsAPI.org source IDs, e.g. "bbc-news"
    category: str = "general"  # only used with country; ignored when sources is set
    count: int = 10


@dataclass
class MoodBrief:
    mood_summary: str
    emotional_posture: str
    key_triggers: list[str]


@dataclass
class AudienceProfile:
    name: str
    audience: str
    language: str
    tone: str


@dataclass
class StrategyBrief:
    target_audience: str
    output_language: str
    tone: str


@dataclass
class Community:
    name: str
    target_audience: str
    output_language: str
    tone: str
    topics: list[str] = field(default_factory=list)
    news_sources: list[NewsSource] = field(default_factory=list)
    panels: int = 1
    layout: str = "horizontal"

    def to_brief(self) -> StrategyBrief:
        return StrategyBrief(
            target_audience=self.target_audience,
            output_language=self.output_language,
            tone=self.tone,
        )


@dataclass
class PanelConcept:
    scene: str
    caption: str
    beat: str


@dataclass
class CartoonLayout:
    panels: int = 1
    direction: str = "horizontal"


@dataclass
class CartoonConcept:
    full_text: str
    image_prompt: str
    iteration: int
    panels: list[PanelConcept] | None = None
    title: str = ""


@dataclass
class Critique:
    feedback: str
    approved: bool
    language_check_passed: bool


@dataclass
class EnrichedBrief:
    target_audience: str
    output_language: str
    tone: str
    cultural_angle: str
    culturally_loaded_references: list[str]
    joke_type: str = ""


@dataclass
class ResearchSource:
    # One real source from a panelist provider's own web search call (Gemini
    # grounding, Claude web search, or xAI's search tool) — title and URL are
    # taken verbatim from that provider's own response (Spec 042 FR-003).
    title: str
    url: str


@dataclass
class ResearchDigest:
    # One provider's own grounded findings summary plus every real source backing
    # it — up to three of these exist per run, one per panelist provider, never
    # merged into a single shared digest. The published Sources list is always the
    # deduplicated union of every digest's `sources` (Spec 042 FR-011) — never
    # parsed from or trusted to LLM-authored text.
    summary: str
    sources: list[ResearchSource] = field(default_factory=list)


@dataclass
class FramerHumor:
    wordplay_scan: bool = True
    joke_types: list[str] = field(
        default_factory=lambda: ["situational", "wordplay", "absurdist", "deadpan"]
    )
    language_register: str = "vernacular"
    inconvenience: int = 0


@dataclass
class SatiristHumor:
    preferred_style: str = "deadpan"
    avoid: list[str] = field(default_factory=list)
    subversion: str = "high"
    joke_explanation: bool = True
    inconvenience: int = 0


@dataclass
class CriticHumor:
    evaluate_joke_mechanics: bool = True
    flag_if_no_subversion: bool = True
    inconvenience: int = 0
    dual_satirist: bool = False


@dataclass
class HumorConfig:
    framer: FramerHumor = field(default_factory=FramerHumor)
    satirist: SatiristHumor = field(default_factory=SatiristHumor)
    critic: CriticHumor = field(default_factory=CriticHumor)


_VALID_PROVIDER_NAMES: frozenset[str] = frozenset({"claude", "gemini", "grok"})

# The providers each providers.yaml section can use (Spec 059 FR-013, FR-014). The
# Google-only roles rely on Google features: search grounding and image creation.
ROLE_PROVIDERS: dict[str, tuple[str, ...]] = {
    "panelists": ("claude", "gemini", "grok"),
    "aggregator": ("claude", "gemini", "grok"),
    "newsletter": ("claude", "gemini", "grok"),
    "audience": ("gemini",),
    "topics": ("gemini",),
    "image": ("gemini",),
    "image_check": ("gemini",),
}
# Every role that is one list of models; panelists is a list of slots
LIST_ROLES = tuple(role for role in ROLE_PROVIDERS if role != "panelists")


@dataclass
class ModelSpec:
    provider: str  # "claude" | "gemini" | "grok"
    model: str
    timeout: float | None = None  # per-call limit in seconds; None = unbounded


@dataclass
class ProvidersConfig:
    # Each inner list is one panelist slot's ordered fallback chain (primary first).
    panelists: list[list[ModelSpec]]
    aggregator: list[ModelSpec]  # ordered fallback chain for the aggregator role
    # The other roles (Spec 059); empty when the file has no such section
    newsletter: list[ModelSpec] = field(default_factory=list)
    audience: list[ModelSpec] = field(default_factory=list)
    topics: list[ModelSpec] = field(default_factory=list)
    image: list[ModelSpec] = field(default_factory=list)
    image_check: list[ModelSpec] = field(default_factory=list)


@dataclass
class PersonaConfig:
    name: str
    providers: list[LLMProvider]
    system_prompt: str
    max_tokens: int = 2048


@dataclass
class DualLoopResult:
    iteration: int
    proposer_output: str
    reviewer_verdict: str
    reviewer_feedback: str
    final_say: bool


@dataclass
class ConversationTurn:
    iteration: int
    role: str
    text: str
    # "APPROVED", "NEEDS REVISION", "FINAL_SAY" on reviewer turns; "" on proposer turns
    verdict: str


@dataclass
class ConversationLog:
    loop_name: str
    turns: list[ConversationTurn] = field(default_factory=list)


@dataclass
class TokenUsage:
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    # Spec 058: provider stop/finish reason when exposed, so a truncated reply can be
    # told apart from a reply that ignored the requested format.
    stop_reason: str | None = None


@dataclass
class AgentTelemetry:
    agent_name: str
    duration_seconds: float
    iterations: int
    calls: list[TokenUsage] = field(default_factory=list)

    @property
    def total_input_tokens(self) -> int:
        return sum(c.input_tokens for c in self.calls)

    @property
    def total_output_tokens(self) -> int:
        return sum(c.output_tokens for c in self.calls)

    @property
    def total_cost_usd(self) -> float:
        return sum(c.cost_usd for c in self.calls)


@dataclass
class RunTelemetry:
    agents: list[AgentTelemetry] = field(default_factory=list)

    @property
    def total_duration_seconds(self) -> float:
        return sum(a.duration_seconds for a in self.agents)

    @property
    def total_cost_usd(self) -> float:
        return sum(a.total_cost_usd for a in self.agents)

    @property
    def total_input_tokens(self) -> int:
        return sum(a.total_input_tokens for a in self.agents)

    @property
    def total_output_tokens(self) -> int:
        return sum(a.total_output_tokens for a in self.agents)


@dataclass
class LoopOutput:
    verdict: str
    log: ConversationLog
    telemetry: AgentTelemetry | None = None


@dataclass
class ImageEvaluation:
    verdict: str  # "APPROVED" or "REJECTED"
    artifacts: list[str]
    is_funny: bool
    funny_notes: str
    model_used: str


@dataclass
class OrderedStory:
    # One newsletter-edition story folder, its position (from its numeric filename
    # prefix, Spec 040 FR-004/005), its linkedin_post.md text, and its summed
    # "Image Generator" cost from telemetry.json (Spec 040 FR-010a).
    path: Path
    order: int
    text: str
    image_generator_cost_usd: float


@dataclass
class EditionMergeResult:
    # The merged article body, the optional network-facing teaser parsed from the
    # same merge call (None when the model omitted ===NOTIFICATION===, Spec 041
    # FR-014), and the optional engagement image path (None when skipped via
    # --no-image or soft-failed, Spec 041 FR-008).
    article_text: str
    notification_text: str | None
    engagement_image_path: str | None
