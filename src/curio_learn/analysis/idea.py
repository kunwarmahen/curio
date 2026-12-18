"""More on this idea: where else the library teaches what a part teaches, and an
explanation of the idea drawn from all of those places.

Finding. Every section of every analyzed video is one short text: its title, summary
and concepts. With an embedder, each text gets a vector (saved per text, so only new
sections are embedded). A section's similarity to a part is its cosine to the mean of
the part's section vectors, or to one of the part's sections when that alone is a close
match (`CLOSE_AT`), so a part spanning two topics still finds each; it matches at
`MATCH_AT`. The mean keeps a part's shared idea: for CS336's three BPE sections, a
lecture summary elsewhere scores 0.83 against the "summary" section alone but 0.79
against the mean. Measured with nomic-embed-text
on a 73-video library: the same idea in another course scores 0.85-0.97 (BPE in
CS336 against Karpathy's tokenizer video: 0.966), loosely related sections 0.80-0.85,
and a topic nothing else covers tops out near 0.78. Without an embedder, BM25 over the
same texts stands in: a section matches at `KEYWORD_MATCH_AT` of the best score.
Matches in the part's own video are kept apart from other videos'; other videos are
grouped, best first, a few sections each. No model calls.

Explaining. The part's transcript and the best-matching sections of other videos are
numbered as passages across the sources (`[n | Source 2, m:ss] text`), and one model
call explains the idea from them, citing passages; code turns each citation into the
start of the best-matching sentence, as Ask does. General knowledge is kept apart.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from pydantic import BaseModel

from curio_learn.analysis import prompts
from curio_learn.analysis.ask import ANSWER_TOKENS, MAX_QUESTION_CHARS, precise_start
from curio_learn.analysis.profiles import learner_brief
from curio_learn.domain import (
    AnswerPart,
    Block,
    Citation,
    IdeaAnswer,
    IdeaMatch,
    IdeaSourceRef,
    IdeaTurn,
    LearningPreferences,
    LLMInfo,
    SectionKind,
    VideoAnalysis,
    fmt_ts,
)
from curio_learn.llm.base import LLMProvider, generate_structured
from curio_learn.processing.normalize import Utterance, approx_tokens
from curio_learn.processing.retrieval import bm25_scores, cosine

# Bump when explaining changes: saved explanations are written again.
IDEA_VERSION = 1
# Sections that teach nothing worth finding again.
SKIP_KINDS = frozenset({SectionKind.INTRO, SectionKind.SPONSOR, SectionKind.META, SectionKind.OUTRO})
MATCH_AT = 0.80  # cosine of section embeddings
CLOSE_AT = 0.86  # much the same idea
KEYWORD_MATCH_AT = 0.35  # share of the best BM25 score, without embeddings
HERE_MAX = 4  # matches shown from the part's own video
VIDEOS_MAX = 8  # other videos shown
PER_VIDEO = 3  # matches shown per other video
HISTORY_TURNS = 4


@dataclass(frozen=True)
class SectionDoc:
    """A section as a text to match."""

    analysis_id: str
    video_id: str
    section_id: str
    title: str
    what_you_learn: str
    start_s: float
    end_s: float
    kind: SectionKind
    concepts: tuple[str, ...]
    text: str


def section_docs(analysis: VideoAnalysis) -> list[SectionDoc]:
    out = []
    for s in analysis.sections:
        sec = s.section
        concepts = tuple(
            dict.fromkeys(c.strip() for c in [*sec.key_concepts, *s.evaluation.introduces_concepts] if c.strip())
        )
        text = f"{sec.title}. {sec.summary}" + (f" Concepts: {', '.join(concepts)}." if concepts else "")
        out.append(
            SectionDoc(
                analysis_id=analysis.id,
                video_id=analysis.video.video_id,
                section_id=sec.id,
                title=sec.title,
                what_you_learn=s.evaluation.what_you_learn or sec.summary,
                start_s=sec.start_s,
                end_s=sec.end_s,
                kind=sec.kind,
                concepts=concepts,
                text=text,
            )
        )
    return out


def find_related(
    part: Sequence[SectionDoc],
    library: Sequence[SectionDoc],
    vectors: Mapping[str, Sequence[float]] | None = None,
) -> tuple[list[tuple[SectionDoc, float]], str]:
    """Sections of `library` on the idea of `part`, best first, with a similarity in 0-1,
    and the search used ("semantic", or "keyword" without vectors for every text)."""
    mine = {(d.analysis_id, d.section_id) for d in part}
    cands = [d for d in library if (d.analysis_id, d.section_id) not in mine and d.kind not in SKIP_KINDS]
    if not part or not cands:
        return [], "semantic" if vectors else "keyword"
    if vectors and all(d.text in vectors for d in part):
        qs = [vectors[d.text] for d in part]
        mean = [sum(col) / len(qs) for col in zip(*qs, strict=True)]

        def similarity(v: Sequence[float]) -> float:
            best = max(cosine(q, v) for q in qs)
            return max(cosine(mean, v), best if best >= CLOSE_AT else 0.0)

        scored = [(d, similarity(vectors[d.text])) for d in cands if d.text in vectors]
        hits = [(d, round(s, 3)) for d, s in scored if s >= MATCH_AT]
        return sorted(hits, key=lambda x: -x[1]), "semantic"
    scores = bm25_scores(" ".join(d.text for d in part), [d.text for d in cands])
    top = max(scores, default=0.0)
    if top <= 0:
        return [], "keyword"
    hits = [(d, round(s / top, 3)) for d, s in zip(cands, scores, strict=True) if s >= KEYWORD_MATCH_AT * top]
    return sorted(hits, key=lambda x: -x[1]), "keyword"


def to_match(d: SectionDoc, similarity: float, search: str) -> IdeaMatch:
    return IdeaMatch(
        analysis_id=d.analysis_id,
        video_id=d.video_id,
        section_id=d.section_id,
        title=d.title,
        what_you_learn=d.what_you_learn,
        start_s=d.start_s,
        end_s=d.end_s,
        similarity=similarity,
        close=search == "semantic" and similarity >= CLOSE_AT,
    )


def group_related(
    hits: Sequence[tuple[SectionDoc, float]], analysis_id: str, search: str
) -> tuple[list[IdeaMatch], list[tuple[str, list[IdeaMatch]]]]:
    """Matches in the part's own analysis (at most `HERE_MAX`), and other videos' matches
    grouped by analysis, best video first (at most `VIDEOS_MAX`, `PER_VIDEO` each)."""
    here = [to_match(d, s, search) for d, s in hits if d.analysis_id == analysis_id][:HERE_MAX]
    groups: dict[str, list[IdeaMatch]] = {}
    for d, s in hits:
        if d.analysis_id == analysis_id:
            continue
        group = groups.setdefault(d.analysis_id, [])
        if len(group) < PER_VIDEO:
            group.append(to_match(d, s, search))
    return here, list(groups.items())[:VIDEOS_MAX]


def youtube_query(part: Sequence[SectionDoc]) -> str:
    """Words to search YouTube with for the idea: the part's first concept, else its title."""
    for d in part:
        for c in d.concepts:
            if len(c) > 2:
                return c
    return part[0].title if part else ""


# ------------------------------------------------------------------ explaining


class IdeaPartOut(BaseModel):
    text: str
    passages: list[int]


class IdeaAnswerOut(BaseModel):
    parts: list[IdeaPartOut]
    covered: bool
    outside_knowledge: str


@dataclass
class IdeaText:
    """A source to read: the stretches of one video that teach the idea."""

    position: int  # 1: the video of the part watched
    analysis: VideoAnalysis
    blocks: list[Block]  # only the stretches to read, in time order
    units: Sequence[Utterance]
    titles: list[str]  # the sections read

    @property
    def label(self) -> str:
        return f"Source {self.position}"


def default_question(idea: str) -> str:
    """The question shown for an explanation: the idea by its first section's title."""
    return f"Explain {idea.split(' / ')[0]}"


def _render_sources(texts: Sequence[IdeaText]) -> str:
    lines = []
    for t in texts:
        what = "the part the learner is watching" if t.position == 1 else "another video in their library"
        lines.append(f"- {t.label} ({what}): {t.analysis.video.title}. Sections read: {'; '.join(t.titles)}")
    return "\n".join(lines)


def _render_history(history: Sequence[IdeaTurn]) -> str:
    return "\n\n".join(f"Learner: {h.question}\nCurio: {h.answer}" for h in history[-HISTORY_TURNS:])


def explain_idea(
    provider: LLMProvider,
    *,
    model: str,
    idea: str,
    prefs: LearningPreferences,
    texts: Sequence[IdeaText],
    question: str = "",
    history: Sequence[IdeaTurn] = (),
    budget_tokens: int,
    retries: int = 2,
) -> IdeaAnswer:
    """Explain the idea (or answer `question` about it) from `texts`: the part first, then
    other videos, best match first. Sources are read whole while they fit the budget;
    the part is always read, cut at the budget if it must be."""
    started = time.monotonic()
    asked = " ".join(question.split())[:MAX_QUESTION_CHARS]
    shown: list[tuple[int, IdeaText, Block]] = []  # (passage number, source, block)
    used, read, cut = 0, [], False
    for t in texts:
        cost = sum(approx_tokens(b.text) + 10 for b in t.blocks)
        if t.position != 1 and used + cost > budget_tokens:
            cut = True
            continue
        for b in t.blocks:
            c = approx_tokens(b.text) + 10
            if used + c > budget_tokens:
                cut = True
                break
            shown.append((len(shown) + 1, t, b))
            used += c
        read.append(t)
    lines, prev = [], None
    for n, t, b in shown:
        if prev is not None and (prev[0] is not t or b.index != prev[1] + 1):
            lines.append("…")
        lines.append(f"[{n} | {t.label}, {fmt_ts(b.start_s)}] {b.text}")
        prev = (t, b.index)
    shared = prompts.idea_shared_prefix(
        idea=idea, brief=learner_brief(prefs), sources=_render_sources(read), transcript="\n".join(lines)
    )
    out = generate_structured(
        provider,
        IdeaAnswerOut,
        model=model,
        system=prompts.IDEA_EXPLAIN_SYSTEM,
        user=prompts.idea_user(idea=idea, question=asked, history=_render_history(history)),
        shared_prefix=shared,
        max_tokens=ANSWER_TOKENS + 800,
        retries=retries,
        task="idea[explain]",
    )

    by_n = {n: (t, b) for n, t, b in shown}
    warnings: list[str] = []
    dropped = 0
    parts: list[AnswerPart] = []
    for part in out.parts:
        text = part.text.strip()
        if not text:
            continue
        cites: dict[tuple[str, float], Citation] = {}
        for n in part.passages:
            hit = by_n.get(n)
            if hit is None:
                dropped += 1
                continue
            t, b = hit
            at = precise_start(text, b, t.units)
            key = (t.analysis.video.video_id, at)
            cites.setdefault(key, Citation(start_s=at, video_id=key[0], analysis_id=t.analysis.id, lecture=t.position))
        parts.append(AnswerPart(text=text, citations=sorted(cites.values(), key=lambda c: (c.lecture, c.start_s))))
    if dropped:
        warnings.append(f"Ignored {dropped} citation(s) of passages the model wasn't shown.")
    covered = out.covered and bool(parts)
    if covered and not any(p.citations for p in parts):
        warnings.append("This answer cites no video; treat it with care.")
    if cut:
        warnings.append(f"Curio read {len(read)} of {len(texts)} sources; the rest didn't fit the model's context.")
    return IdeaAnswer(
        question=asked or default_question(idea),
        parts=parts,
        covered=covered,
        outside_knowledge=out.outside_knowledge.strip(),
        sources=[
            IdeaSourceRef(
                position=t.position,
                analysis_id=t.analysis.id,
                video_id=t.analysis.video.video_id,
                title=t.analysis.video.title,
            )
            for t in read
        ],
        warnings=warnings,
        llm=LLMInfo(provider=provider.name, models={"ask": model}),
        elapsed_s=round(time.monotonic() - started, 1),
    )
