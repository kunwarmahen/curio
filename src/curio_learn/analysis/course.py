"""A course playlist: the best parts of several lectures under one time budget.

1. Collect every watchable section of every lecture (no intros, outros, housekeeping
   or sponsor reads, nothing rated skip, no optional section under 2 minutes). Scores come from each lecture's analysis;
   half of each is the section's rank within its lecture, so they compare across
   lectures.
2. Find sections in different lectures that may teach the same thing: embedding
   similarity of title, summary and concepts (TF-IDF without an embedder), the two
   best matches per section, the closest pairs first (up to 6 a lecture).
3. The LLM judges those pairs from summaries and transcript excerpts: repeat (watch
   one), overlap (both add something) or different, and which one to keep.
4. One selection across the course (the same selector as a lecture's playlist): a
   repeat's other half is ruled out once one half is chosen, and the half to skip
   starts lower. Chosen sections play in lecture order, neighbours merged.
5. A checklist of what's easy to miss for the learner's goal, written from the
   course outline; every point cites sections, and code keeps only real ones.
"""

from __future__ import annotations

import logging
import math
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from curio_learn.analysis import prompts
from curio_learn.analysis.curriculum import Placed, Similar, Source, order_sections, outside_needs
from curio_learn.analysis.playlist import (
    BEYOND_BUDGET,
    NeedOutcome,
    OutsideNeed,
    PlaylistConfig,
    _segment,
    cover_needs,
    select_sections,
)
from curio_learn.analysis.profiles import learner_brief
from curio_learn.analysis.redundancy import similarity_matrix
from curio_learn.domain import (
    AnalysisStatus,
    ChecklistItem,
    CourseNeed,
    CoursePair,
    CoursePart,
    CoursePlan,
    CourseRef,
    CourseRepeat,
    Importance,
    LearningPreferences,
    LLMInfo,
    ScoredSection,
    SectionKind,
    VideoAnalysis,
    fmt_ts,
)
from curio_learn.errors import LLMError
from curio_learn.llm.base import LLMProvider, generate_structured
from curio_learn.processing.normalize import Utterance, approx_tokens
from curio_learn.processing.retrieval import Embedder, cosine

log = logging.getLogger(__name__)

Progress = Callable[[str], None]

NOT_WATCHABLE = {SectionKind.INTRO, SectionKind.OUTRO, SectionKind.META, SectionKind.SPONSOR}
# Optional sections shorter than this only fill leftover time, out of context.
MIN_OPTIONAL_S = 120.0
# A repeat's weaker half starts this many points lower, so the stronger half is tried first.
REPEAT_PENALTY = 15.0
# A section the learner has watched starts this many points lower when the playlist is
# built again, so new material is preferred; a strong one can still win.
WATCHED_PENALTY = 15.0
PAIRS_PER_CALL = 12
# Repeat verdicts are asked at temperature 0. At 0.2, three runs over CS329Z's 60 pairs
# disagreed on 10; every "repeat" was a one-in-three call, so a rebuild could drop a
# section one day and keep it the next. At 0 the runs were identical.
PAIR_TEMPERATURE = 0.0
# A curriculum: each section rated for the curriculum's goal once (`rate_goal_fit`); a
# section's score for the selection is then `GOAL_SHARE` of its fit's points and the
# rest its own video's score, which ranks it only within that video.
# "spine": the core sections chosen as the clearest teaching of each idea the goal names
# (`goal_spine`), so each idea gets in before more of one source's core does. The ideas
# come most important first, and the selection takes each one's first section in that
# order, within `PlaylistConfig.spine_share` of the playlist (`select_sections`' `first`).
GoalFit = Literal["core", "supporting", "aside"]
FIT_POINTS: dict[str, float] = {"spine": 100.0, "core": 80.0, "supporting": 55.0, "aside": 20.0}
FIT_ORDER = ("spine", "core", "supporting", "aside")
GOAL_SHARE = 0.5
FIT_BATCH = 100  # sections a call
SPINE_FILL_MAX = 6  # ideas the spine's second look may add


class PairVerdictOut(BaseModel):
    pair: str
    relation: Literal["repeat", "overlap", "different"]
    keep: Literal["A", "B"]
    reason: str


class OverlapOut(BaseModel):
    verdicts: list[PairVerdictOut]


class GoalFitOut(BaseModel):
    section: str
    fit: GoalFit


class GoalFitsOut(BaseModel):
    ratings: list[GoalFitOut]


class SpineIdeaOut(BaseModel):
    idea: str
    must: bool  # a short playlist can't do without it
    # Capped in the schema only, as the checklist.
    sections: list[str] = Field(json_schema_extra={"maxItems": 3})


class GoalSpineOut(BaseModel):
    ideas: list[SpineIdeaOut] = Field(json_schema_extra={"maxItems": 20})


class GoalNamedOut(BaseModel):
    topic: str  # an idea or skill the goal names, and how it asks for it
    taught_by: str  # the spine idea that teaches it that way, or "" for none


class SpineFillOut(BaseModel):
    named: list[GoalNamedOut] = Field(json_schema_extra={"maxItems": 12})
    ideas: list[SpineIdeaOut] = Field(json_schema_extra={"maxItems": SPINE_FILL_MAX})


class ChecklistPointOut(BaseModel):
    text: str
    why: str
    sections: list[str]


class ChecklistOut(BaseModel):
    # Capped in the schema only: on a long course the model writes points past the 8 to 12
    # the prompt asks for until the output runs out and the JSON is cut off. Not validated,
    # so a provider that ignores the cap still gives a checklist (the first 12 are kept).
    points: list[ChecklistPointOut] = Field(json_schema_extra={"maxItems": 12})


@dataclass
class Lecture:
    position: int
    analysis: VideoAnalysis
    units: Sequence[Utterance]
    label: str = ""  # "Lecture 3", "Guest lecture"; defaults to the position

    @property
    def name(self) -> str:
        return self.label or f"Lecture {self.position}"


@dataclass
class Item:
    key: str  # "L3.S05"
    lecture: Lecture
    scored: ScoredSection

    @property
    def section(self):
        return self.scored.section

    def ref(self) -> CourseRef:
        s = self.section
        return CourseRef(
            lecture=self.lecture.position,
            video_id=self.lecture.analysis.video.video_id,
            analysis_id=self.lecture.analysis.id,
            section_id=s.id,
            title=s.title,
            start_s=s.start_s,
            end_s=s.end_s,
        )

    def describe(self) -> str:
        s, ev = self.section, self.scored.evaluation
        concepts = f" Concepts: {', '.join(s.key_concepts)}." if s.key_concepts else ""
        learn = f" Teaches: {ev.what_you_learn}" if ev.what_you_learn else ""
        return f"{s.title}. {s.summary}{concepts}{learn}"


@dataclass
class Pair:
    id: str
    a: Item  # the earlier lecture
    b: Item
    similarity: float
    relation: str = ""
    keep: str = ""
    reason: str = ""

    @property
    def kept(self) -> Item:
        return self.a if self.keep == "A" else self.b

    @property
    def other(self) -> Item:
        return self.b if self.keep == "A" else self.a


def course_items(lectures: Sequence[Lecture], keep: set[tuple[str, str]] = frozenset()) -> list[Item]:
    """The sections that can go in the course playlist; `keep` (analysis id, section id)
    are always included (the learner's pins), even ones marked skip."""
    return [
        Item(f"L{lec.position}.{s.section.id}", lec, s)
        for lec in lectures
        for s in lec.analysis.sections
        if (lec.analysis.id, s.section.id) in keep
        or (
            s.importance != Importance.SKIP
            and s.section.kind not in NOT_WATCHABLE
            and not (s.importance == Importance.OPTIONAL and s.section.duration_s < MIN_OPTIONAL_S)
        )
    ]


def _similarities(items: list[Item], embedder: Embedder | None) -> list[list[float]]:
    texts = [it.describe() for it in items]
    if embedder is not None:
        try:
            vecs = embedder.embed(texts, kind="document")
            return [[cosine(a, b) for b in vecs] for a in vecs]
        except Exception as exc:  # embeddings are an optional improvement
            log.warning("Embeddings unavailable for the course (%s); using word overlap", exc)
    return similarity_matrix(texts)


def candidate_pairs(items: list[Item], sim: list[list[float]], *, max_pairs: int, per_item: int = 2) -> list[Pair]:
    """Each section's closest sections in other lectures (`per_item` of them); the
    closest pairs overall."""
    best: dict[tuple[int, int], float] = {}
    for i, it in enumerate(items):
        others = [j for j, o in enumerate(items) if o.lecture.position != it.lecture.position]
        for j in sorted(others, key=lambda j: -sim[i][j])[:per_item]:
            a, b = sorted((i, j), key=lambda k: (items[k].lecture.position, items[k].section.start_s))
            best[(a, b)] = sim[i][j]
    ranked = sorted(best.items(), key=lambda kv: -kv[1])[:max_pairs]
    return [Pair(f"p{n}", items[a], items[b], s) for n, ((a, b), s) in enumerate(ranked, 1)]


def _excerpt(item: Item, words: int = 160) -> str:
    """What is said in the section: its opening and a passage from the middle."""
    s = item.section
    text = " ".join(u.text for u in item.lecture.units if s.start_s <= u.start_s < s.end_s).split()
    if len(text) <= words:
        return " ".join(text)
    half = words // 2
    mid = len(text) // 2
    return " ".join(text[:half]) + " … " + " ".join(text[mid : mid + half])


def _render_pair(p: Pair) -> str:
    def side(label: str, it: Item) -> str:
        s = it.section
        return (
            f"{label}: {it.lecture.name} ({it.lecture.analysis.video.title}), "
            f'{fmt_ts(s.start_s)}–{fmt_ts(s.end_s)}\n{it.describe()}\nExcerpt: "{_excerpt(it)}"'
        )

    return f"### Pair {p.id}\n{side('A', p.a)}\n{side('B', p.b)}"


def judge_pairs(
    provider: LLMProvider,
    pairs: list[Pair],
    *,
    model: str,
    shared: str,
    retries: int,
    progress: Progress,
) -> int:
    """Fill in each pair's verdict. Returns how many pairs got none."""
    by_id = {p.id: p for p in pairs}
    batches = [pairs[i : i + PAIRS_PER_CALL] for i in range(0, len(pairs), PAIRS_PER_CALL)]
    for n, batch in enumerate(batches, 1):
        progress(f"Checking {len(pairs)} possible repeats across lectures (batch {n} of {len(batches)})")
        out = generate_structured(
            provider,
            OverlapOut,
            model=model,
            system=prompts.COURSE_OVERLAP_SYSTEM,
            user=prompts.course_overlap_user(
                pairs="\n\n".join(_render_pair(p) for p in batch), ids=[p.id for p in batch]
            ),
            shared_prefix=shared,
            max_tokens=90 * len(batch) + 300,
            retries=retries,
            task=f"course[overlap {n}]",
            temperature=PAIR_TEMPERATURE,
        )
        for v in out.verdicts:
            p = by_id.get(v.pair.strip().lower())
            if p is not None and not p.relation:
                p.relation, p.keep, p.reason = v.relation, v.keep, " ".join(v.reason.split())
    return sum(not p.relation for p in pairs)


def _outline(
    items: list[Item],
    lectures: Sequence[Lecture],
    budget_tokens: int,
    *,
    core: set[str] = frozenset(),
    rank: Callable[[Item], float] | None = None,
) -> str:
    """The course outline for the checklist; summaries of weaker sections (by `rank`,
    the video's score by default) are dropped when it doesn't fit. `core` items (a
    curriculum's sections central to its goal) are marked."""

    def render(full: set[str]) -> str:
        parts = []
        for lec in lectures:
            parts.append(f"## {lec.name}: {lec.analysis.video.title}")
            for it in items:
                if it.lecture is not lec:
                    continue
                s = it.section
                line = f"{it.key} [{fmt_ts(s.start_s)}] {s.title}"
                if core and it.key in core:
                    line += " [core]"
                if it.key in full:
                    concepts = f" ({', '.join(s.key_concepts)})" if s.key_concepts else ""
                    line += f": {s.summary}{concepts}"
                parts.append(line)
        return "\n".join(parts)

    ranked = sorted(items, key=lambda it: -(rank(it) if rank else it.scored.score.final))
    keep = len(ranked)
    text = render({it.key for it in ranked})
    while approx_tokens(text) > budget_tokens and keep > 0:
        keep = int(keep * 0.8)
        text = render({it.key for it in ranked[:keep]})
    return text


def write_checklist(
    provider: LLMProvider,
    items: list[Item],
    lectures: Sequence[Lecture],
    *,
    chosen: set[str],
    model: str,
    shared: str,
    budget_tokens: int,
    retries: int,
    goal: str = "",
    fits: dict[str, str] | None = None,
) -> tuple[list[ChecklistItem], int]:
    """The checklist and how many points cited no real section (dropped). With a
    curriculum's `goal` and `fits` (item key to fit), the outline marks its core
    sections and keeps the summaries of the ones that fit the goal best."""
    by_key = {it.key: it for it in items}
    fits = fits or {}
    core = {k for k, f in fits.items() if f in ("spine", "core")}
    rank = (lambda it: goal_score(it.scored.score.final, fits.get(it.key))) if fits else None
    outline = _outline(items, lectures, budget_tokens, core=core, rank=rank)
    out = generate_structured(
        provider,
        ChecklistOut,
        model=model,
        system=prompts.COURSE_CHECKLIST_SYSTEM,
        user=prompts.course_checklist_user(outline=outline, goal=goal),
        shared_prefix=shared,
        max_tokens=2500,
        retries=retries,
        task="course[checklist]",
    )
    points, dropped = [], 0
    for p in out.points[:12]:
        keys = list(dict.fromkeys(section_key(k) for k in p.sections))
        refs = [by_key[k] for k in keys if k in by_key][:3]
        text = " ".join(p.text.split())
        if not refs or not text:
            dropped += 1
            continue
        refs.sort(key=lambda it: (it.lecture.position, it.section.start_s))
        points.append(
            ChecklistItem(
                text=text,
                why=" ".join(p.why.split()),
                refs=[it.ref() for it in refs],
                in_playlist=any(it.key in chosen for it in refs),
            )
        )
    return points, dropped


_KEY = re.compile(r"L\s*(\d+)\s*\.\s*S\s*(\d+)", re.I)


def section_key(text: str) -> str:
    """The section id a model cited ("L3.S05"), wherever it is in what it wrote: on a
    35-lecture curriculum the model copied whole outline lines ("L12.S06 [10:56]
    Interpreting the Gradient Vector") and the checklist dropped 8 of 12 points."""
    m = _KEY.search(text)
    return f"L{int(m[1])}.S{int(m[2]):02d}" if m else text.strip().upper()


def other_goal_warning(names: list[str]) -> str:
    """One line for the lectures analyzed for another goal, not one per lecture: a
    35-lecture curriculum listed 11."""
    if len(names) == 1:
        return f"{names[0]} was analyzed for another goal; its sections are scored for that goal."
    shown = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
    return f"{len(names)} lectures were analyzed for another goal ({shown}); their sections are scored for it."


def goal_score(score: float, fit: str | None, share: float = GOAL_SHARE) -> float:
    """A section's score for a curriculum: its video's score blended with how well it
    fits the goal. A section with no rating counts as supporting. A spine section scores
    100 whatever its video's score: the spine is the goal's ideas, one section each, and
    a video's own ranking would favour one source's spine over another's (3Blue1Brown's
    gradient descent at 73 lost to Karpathy's sections at 100)."""
    if fit == "spine" and share > 0:
        return 100.0
    return round((1 - share) * score + share * FIT_POINTS.get(fit or "supporting", FIT_POINTS["supporting"]), 2)


def part_fit(part: CoursePart, items: Sequence[Item], fits: dict[str, str]) -> str:
    """A part's fit: the best of its sections' (by item key in `fits`)."""
    keys = {it.key for it in items if it.lecture.analysis.id == part.analysis_id and it.section.id in part.section_ids}
    got = {fits[k] for k in keys if k in fits}
    return next((f for f in FIT_ORDER if f in got), "")


def fit_key(item: Item) -> str:
    """How a rating is saved: by video and section, so it survives reordering."""
    return f"{item.lecture.analysis.video.video_id}:{item.section.id}"


def rate_goal_fit(
    provider: LLMProvider,
    items: list[Item],
    lectures: Sequence[Lecture],
    *,
    goal: str,
    model: str,
    shared: str,
    retries: int,
    progress: Progress,
    batch: int = FIT_BATCH,
) -> tuple[dict[str, str], int]:
    """Each item's fit for the goal, by item key, and how many got none. Batches are
    about the same size (at most `batch`) and keep a lecture's sections together where
    they can; every call sees all lecture titles."""
    titles = "\n".join(f"{lec.name}: {lec.analysis.video.title}" for lec in lectures)
    # Even batches: a lecture rated alone at the end came back all aside (CS329Z's
    # evaluation lecture, 22 sections), with nothing beside it to compare.
    batch = math.ceil(len(items) / max(1, math.ceil(len(items) / batch)))
    batches: list[list[Item]] = []
    for it in items:
        if (
            batches
            and len(batches[-1]) < batch
            and (batches[-1][-1].lecture is it.lecture or len(batches[-1]) + _left_in(items, it) <= batch)
        ):
            batches[-1].append(it)
        else:
            batches.append([it])
    fits: dict[str, str] = {}
    for n, group in enumerate(batches, 1):
        progress(f"Rating {len(items)} sections for the goal (batch {n} of {len(batches)})")
        ids = [it.key for it in group]
        try:
            out = generate_structured(
                provider,
                GoalFitsOut,
                model=model,
                system=prompts.GOAL_FIT_SYSTEM,
                user=prompts.goal_fit_user(
                    goal=goal,
                    lectures=titles,
                    sections="\n".join(f"{it.key} {it.section.title}: {it.section.summary}" for it in group),
                    ids=ids,
                ),
                shared_prefix=shared,
                max_tokens=25 * len(group) + 300,
                retries=retries,
                task=f"course[goal fit {n}]",
                temperature=PAIR_TEMPERATURE,
            )
        except LLMError as exc:
            log.warning("Goal fit batch %d failed: %s", n, exc)
            continue
        wanted = set(ids)
        for r in out.ratings:
            key = section_key(r.section)
            if key in wanted and key not in fits:
                fits[key] = r.fit
    return fits, sum(it.key not in fits for it in items)


def goal_spine(
    provider: LLMProvider,
    items: list[Item],
    *,
    goal: str,
    model: str,
    shared: str,
    retries: int,
) -> list[list[str]]:
    """The goal's ideas, most important first, each as the keys of the core `items` the
    model chose to teach it, its main section first (only real keys, each once; an idea
    left with none is dropped). Asked to list the ideas by importance, the model listed
    them in learning order (deep learning: attention last, so out at 1 hour); a must flag
    per idea is asked instead, and the must ideas come first, each group in its order.

    Then a second look, shown the spine and every other core section (lectures with no
    idea marked): the model lists the ideas the goal names and the spine idea teaching
    each, then may add up to `SPINE_FILL_MAX` ideas for what's missing. Each wording of
    the first call left something out (RAG from CS329Z with one, 3Blue1Brown's backprop
    walkthrough from deep learning with the other); shown only the lectures with no idea,
    the model took SGD from the backprop lecture, and listing the goal's ideas first
    ("how neural networks learn") brought the walkthrough in. A goal naming no ideas
    ("Build AI agents") gets only the lecture check. A failed second look keeps the first
    answer."""
    out = generate_structured(
        provider,
        GoalSpineOut,
        model=model,
        system=prompts.GOAL_SPINE_SYSTEM,
        user=prompts.goal_spine_user(goal=goal, sections=_by_lecture(items)),
        shared_prefix=shared,
        max_tokens=2000,  # 1200 cut a 17-idea answer off once
        retries=retries,
        task="course[goal spine]",
        temperature=PAIR_TEMPERATURE,
    )
    known, used = {it.key for it in items}, set()
    ideas = _spine_ideas(out.ideas, known, used)
    by_key = {it.key: it for it in items}
    covered = {by_key[k].lecture.position for _, keys in ideas for k in keys}
    others = [it for it in items if it.key not in used]
    left = {it.lecture.position for it in others if it.lecture.position not in covered}
    if ideas and others:
        spine = "\n".join(
            f"- {name}: " + "; ".join(f"{k} {by_key[k].section.title}" for k in keys)
            for name, keys in _named(out.ideas, ideas)
        )
        try:
            more = generate_structured(
                provider,
                SpineFillOut,
                model=model,
                system=prompts.GOAL_SPINE_FILL_SYSTEM,
                user=prompts.goal_spine_fill_user(
                    goal=goal,
                    spine=spine,
                    sections=_by_lecture(others, mark=left),
                ),
                shared_prefix=shared,
                max_tokens=1500,
                retries=retries,
                task="course[goal spine, second look]",
                temperature=PAIR_TEMPERATURE,
            )
            log.info(
                "Spine's second look: %s",
                "; ".join(f"{n.topic} -> {n.taught_by or 'none'}" for n in more.named),
            )
            ideas += _spine_ideas(more.ideas[:SPINE_FILL_MAX], {it.key for it in others}, used)
        except LLMError as exc:
            log.warning("The spine's second look failed (%s); keeping the first answer", exc)
    ideas.sort(key=lambda m: not m[0])  # must first; stable: the first answer's before the added
    return [keys for _, keys in ideas]


def _by_lecture(items: list[Item], mark: set[int] = frozenset()) -> str:
    """Section lines under their lecture's heading; a lecture in `mark` (by position)
    is headed as having no idea in the spine."""
    lines, last = [], None
    for it in items:
        if it.lecture is not last:
            note = " (no idea in the spine)" if it.lecture.position in mark else ""
            lines.append(f"## {it.lecture.name}: {it.lecture.analysis.video.title}{note}")
            last = it.lecture
        lines.append(f"{it.key} {it.section.title}")
    return "\n".join(lines)


def _spine_ideas(out: list[SpineIdeaOut], known: set[str], used: set[str]) -> list[tuple[bool, list[str]]]:
    """(must, keys) per idea, in the model's order: only `known` keys, none in `used`
    (which it extends); an idea left with none is dropped."""
    ideas = []
    for idea in out:
        keys = []
        for k in (section_key(k) for k in idea.sections):
            if k in known and k not in used:
                used.add(k)
                keys.append(k)
        if keys:
            ideas.append((idea.must, keys))
    return ideas


def _named(out: list[SpineIdeaOut], ideas: list[tuple[bool, list[str]]]) -> list[tuple[str, list[str]]]:
    """Each kept idea's name from the model's answer (matched by its first key)."""
    names = {}
    for idea in out:
        for k in idea.sections:
            names.setdefault(section_key(k), idea.idea)
    return [(names.get(keys[0], ""), keys) for _, keys in ideas]


def _left_in(items: list[Item], it: Item) -> int:
    """How many sections of `it`'s lecture there are (a lecture starts a new batch when
    it doesn't fit in the current one)."""
    return sum(x.lecture is it.lecture for x in items)


def _for_course(
    item: Item,
    *,
    penalty: float = 0.0,
    pinned: bool = False,
    fit: str | None = None,
    goal_share: float | None = None,
) -> ScoredSection:
    """A copy of the section keyed for the whole course, for the selector. With a
    `goal_share` (a curriculum with a goal), its score is `goal_score` of its `fit`."""
    s = item.scored
    prefix = f"L{item.lecture.position}."
    base = goal_score(s.score.final, fit, goal_share) if goal_share is not None else s.score.final
    score = s.score.model_copy(update={"final": max(0.0, base - penalty)})
    importance = s.importance
    if any(a.rule == BEYOND_BUDGET for a in s.score.adjustments):
        importance = Importance.ESSENTIAL  # relabeled only for the video's own time budget
    if penalty and importance == Importance.ESSENTIAL:
        importance = Importance.RECOMMENDED
    if pinned and importance == Importance.SKIP:
        importance = Importance.OPTIONAL  # the selector never takes a skip
    return s.model_copy(
        update={
            "section": s.section.model_copy(update={"id": item.key}),
            "evaluation": s.evaluation.model_copy(update={"builds_on": [prefix + b for b in s.evaluation.builds_on]}),
            "score": score,
            "importance": importance,
        }
    )


def course_parts(
    lectures: Sequence[Lecture],
    items: Sequence[Item],
    chosen: set[str],
    related: dict[str, list[CourseRef]],
    config: PlaylistConfig,
    sequence: Sequence[str] | None = None,
) -> list[CoursePart]:
    """The chosen items as playlist parts, in lecture order, merged within a lecture
    like a video playlist. `related` maps an item key to sections of other lectures.
    With `sequence` (every chosen key, in the order to play: a curriculum section by
    section), parts follow it, and sections merge only when they follow each other in
    it and in their lecture."""

    def close(a: Item, b: Item) -> bool:
        return a.lecture is b.lecture and 0 <= b.section.start_s - a.section.end_s <= config.merge_gap_s

    runs: list[list[Item]] = []
    if sequence is None:
        for lec in lectures:
            mine = sorted(
                (it for it in items if it.lecture is lec and it.key in chosen), key=lambda it: it.section.start_s
            )
            for it in mine:
                if runs and close(runs[-1][-1], it):
                    runs[-1].append(it)
                else:
                    runs.append([it])
    else:
        by_key = {it.key: it for it in items}
        for key in sequence:
            it = by_key.get(key)
            if it is None or it.key not in chosen:
                continue
            if runs and close(runs[-1][-1], it):
                runs[-1].append(it)
            else:
                runs.append([it])
    parts: list[CoursePart] = []
    count: dict[int, int] = {}
    for group in runs:
        lec = group[0].lecture
        n = count[lec.position] = count.get(lec.position, 0) + 1
        seg = _segment([it.scored for it in group], n, True, lec.analysis.video.duration_s, config)
        seen: set[tuple[str, str]] = set()
        also = []
        for it in group:
            for ref in related.get(it.key, []):
                if (ref.video_id, ref.section_id) not in seen:
                    seen.add((ref.video_id, ref.section_id))
                    also.append(ref)
        parts.append(
            CoursePart(
                key=f"{lec.analysis.video.video_id}@{int(seg.start_s)}",
                lecture=lec.position,
                video_id=lec.analysis.video.video_id,
                analysis_id=lec.analysis.id,
                section_ids=seg.section_ids,
                title=seg.title,
                start_s=seg.start_s,
                end_s=seg.end_s,
                what_you_learn=seg.what_you_learn,
                why_valuable=seg.why_valuable,
                importance=seg.importance,
                score=seg.score,
                also_in=also[:3],
            )
        )
    return parts


def custom_course_parts(
    lectures: Sequence[Lecture],
    picked: set[tuple[str, str]],
    pairs: Sequence[CoursePair],
    config: PlaylistConfig,
    *,
    groups: dict[str, str] | None = None,
    by_section: bool = False,
    similar: Similar | None = None,
) -> list[CoursePart]:
    """The learner's own course playlist: the sections they picked, as `(analysis id,
    section id)`, made into parts the same way, with related sections from the pairs
    the course playlist judged. In a curriculum built section by section (`by_section`,
    with `groups` as for the plan), they play in that order too."""
    lectures = sorted(lectures, key=lambda lec: lec.position)
    items = [Item(f"L{lec.position}.{s.section.id}", lec, s) for lec in lectures for s in lec.analysis.sections]
    chosen = {it.key for it in items if (it.lecture.analysis.id, it.section.id) in picked}
    key_of = {(it.lecture.analysis.id, it.section.id): it.key for it in items}
    related: dict[str, list[CourseRef]] = {}
    for p in pairs:
        if p.relation in ("overlap", "repeat"):
            for x, y in ((p.a, p.b), (p.b, p.a)):
                k = key_of.get((x.analysis_id, x.section_id))
                if k:
                    related.setdefault(k, []).append(y)
    sequence = None
    if by_section and groups is not None and chosen:
        sources = [
            Source(
                key=lec.analysis.video.video_id,
                analysis=lec.analysis,
                rank=lec.position,
                group=groups.get(lec.analysis.video.video_id, ""),
            )
            for lec in lectures
        ]
        placed = [
            Placed(
                key=it.key,
                source=it.lecture.analysis.video.video_id,
                section_id=it.section.id,
                start_s=it.section.start_s,
            )
            for it in items
            if it.key in chosen
        ]
        sequence = order_sections(placed, sources, [s.key for s in sources], similar)
    return course_parts(lectures, items, chosen, related, config, sequence=sequence)


def _course_needs(outcomes: Sequence[NeedOutcome], items: Sequence[Item]) -> list[CourseNeed]:
    """The plan's record of each chosen section's need from another source: one per
    section and prerequisite, in course order."""
    by_key = {it.key: it for it in items}
    out: list[CourseNeed] = []
    seen: set[tuple[str, str]] = set()
    for o in outcomes:
        it, teacher = by_key.get(o.need.section_id), by_key.get(o.teacher)
        if it is None or teacher is None or (it.key, o.need.prerequisite) in seen:
            continue
        seen.add((it.key, o.need.prerequisite))
        out.append(
            CourseNeed(
                section=it.ref(),
                prerequisite=o.need.prerequisite,
                taught_by=teacher.ref(),
                status=o.status,
                made_room=[by_key[x].ref() for x in o.made_room if x in by_key],
                why=o.why,
            )
        )
    out.sort(key=lambda n: (n.section.lecture, n.section.start_s))
    return out


def build_course_plan(
    provider: LLMProvider,
    *,
    model: str,
    plan_id: str,
    course_id: str,
    lectures: Sequence[Lecture],
    prefs: LearningPreferences,
    budget_s: float,
    config: PlaylistConfig,
    context_tokens: int,
    embedder: Embedder | None = None,
    retries: int = 2,
    progress: Progress = lambda _: None,
    pinned: set[tuple[str, str]] = frozenset(),
    watched: set[tuple[str, str]] = frozenset(),
    groups: dict[str, str] | None = None,
    by_section: bool = False,
    similar: Similar | None = None,
    goal: str = "",
    known_fits: dict[str, str] | None = None,
    known_spine: list[list[str]] | None = None,
    on_fits: Callable[[dict[str, str], list[list[str]]], None] = lambda _f, _s: None,
    goal_share: float = GOAL_SHARE,
) -> CoursePlan:
    """`pinned` and `watched` are (analysis id, section id): pinned sections are always in
    the playlist; watched ones start `WATCHED_PENALTY` points lower.

    A curriculum's `goal`: every section is rated for it (`known_fits`, saved by
    `fit_key`, are reused; `on_fits` gets them all after new ones are rated) and scored
    by `goal_score` for the selection and the checklist. Its spine (`known_spine`, the
    ideas most important first, by `fit_key`) is chosen again when a section is newly
    rated; `on_fits` gets it too."""
    started = time.monotonic()
    warnings: list[str] = []
    lectures = sorted(lectures, key=lambda lec: lec.position)
    items = course_items(lectures, keep=set(pinned))
    ref = {it.key: (it.lecture.analysis.id, it.section.id) for it in items}
    required = {k for k, r in ref.items() if r in pinned}
    seen = {k for k, r in ref.items() if r in watched and k not in required}
    shared = learner_brief(prefs)
    goals = {lec.analysis.preferences.cache_key() for lec in lectures}
    other = [lec.name for lec in lectures if lec.analysis.preferences.cache_key() != prefs.cache_key()]
    if other:
        warnings.append(other_goal_warning(other))
    if len(goals) > 1:
        log.info("Course %s mixes %d goals", course_id, len(goals))

    # 2-3. Repeats across lectures.
    progress("Comparing sections across lectures")
    pairs: list[Pair] = []
    if len(lectures) > 1 and items:
        sim = _similarities(items, embedder)
        pairs = candidate_pairs(items, sim, max_pairs=min(72, max(16, 6 * len(lectures))))
        try:
            missing = judge_pairs(provider, pairs, model=model, shared=shared, retries=retries, progress=progress)
            if missing:
                warnings.append(f"{missing} possible repeat(s) weren't checked; both parts stay in the running.")
        except LLMError as exc:
            warnings.append(f"Couldn't check for repeats across lectures ({exc}); some parts may repeat.")
    repeats = [p for p in pairs if p.relation == "repeat"]

    # 3b. A curriculum: how well each section fits its goal.
    fits: dict[str, str] = {}
    spine: list[list[str]] = []
    if goal.strip() and items:
        saved = known_fits or {}
        by_fit_key = {fit_key(it): it.key for it in items}
        spine = [ks for idea in known_spine or [] if (ks := [by_fit_key[k] for k in idea if k in by_fit_key])]
        fits = {it.key: saved[fit_key(it)] for it in items if fit_key(it) in saved}
        todo = [it for it in items if it.key not in fits]
        if todo:
            new, missing = rate_goal_fit(
                provider,
                todo,
                lectures,
                goal=goal.strip(),
                model=model,
                shared=shared,
                retries=retries,
                progress=progress,
            )
            fits.update(new)
            if not fits:
                warnings.append("Couldn't rate the sections for the curriculum's goal; picked by each video's scores.")
            elif missing:
                warnings.append(f"{missing} section(s) weren't rated for the goal; they count as supporting.")
        changed = bool(todo and fits)
        # The spine is chosen again whenever a section is newly rated (a lecture added),
        # or when none was saved with its ideas' order (saved before it had one).
        if fits and (changed or not spine):
            fits = {k: "core" if f == "spine" else f for k, f in fits.items()}
            spine = []
            core = [it for it in items if fits.get(it.key) == "core"]
            if core:
                progress("Choosing the sections each idea of the goal needs")
                try:
                    spine = goal_spine(provider, core, goal=goal.strip(), model=model, shared=shared, retries=retries)
                    for k in (k for idea in spine for k in idea):
                        fits[k] = "spine"
                    changed = True
                except LLMError as exc:
                    warnings.append(f"Couldn't choose the goal's key sections ({exc}); core sections count alike.")
        if changed:
            by_item = {it.key: it for it in items}
            on_fits(
                {**saved, **{fit_key(by_item[k]): f for k, f in fits.items()}},
                [[fit_key(by_item[k]) for k in idea] for idea in spine],
            )

    # 4. One selection across the course.
    progress("Picking the best parts across the course")
    weaker = {p.other.key for p in repeats}
    merged = [
        _for_course(
            it,
            penalty=(REPEAT_PENALTY if it.key in weaker else 0.0) + (WATCHED_PENALTY if it.key in seen else 0.0),
            pinned=it.key in required,
            fit=fits.get(it.key),
            goal_share=goal_share if fits else None,  # no ratings (none asked, or all failed): as before
        )
        for it in items
    ]
    # A curriculum: a section another course or video needs becomes a prerequisite of the
    # section that needs it (added when it fits, played first), as `builds_on` is within
    # a video. A plain course has no such needs: its lectures are one group.
    sources: list[Source] = []
    outside: list[OutsideNeed] = []
    if groups is not None:
        sources = [
            Source(
                key=lec.analysis.video.video_id,
                analysis=lec.analysis,
                rank=lec.position,
                group=groups.get(lec.analysis.video.video_id, ""),
            )
            for lec in lectures
        ]
        key_of = {(it.lecture.analysis.video.video_id, it.section.id): it.key for it in items}
        rank = {s.key: s.rank for s in sources}
        extra: dict[str, list[str]] = {}
        for src, needs in outside_needs(sources, similar).items():
            for n in needs:
                mine = key_of.get((src, n.section_id))
                teachers = [t for other, sid in n.taught_by.items() if (t := key_of.get((other, sid)))]
                if not mine or not teachers:
                    continue
                # Whole lectures play in source order: only an earlier source can teach it.
                # Section by section, the teacher moves ahead of the section.
                early = [
                    t
                    for other, sid in n.taught_by.items()
                    if (t := key_of.get((other, sid))) and (by_section or rank[other] < rank[src])
                ]
                if early:
                    outside.append(OutsideNeed(section_id=mine, prerequisite=n.prerequisite, teachers=early))
                for teacher in teachers:
                    if teacher not in extra.get(mine, []):
                        extra.setdefault(mine, []).append(teacher)
        merged = [
            m.model_copy(
                update={
                    "evaluation": m.evaluation.model_copy(
                        update={"builds_on": [*m.evaluation.builds_on, *extra[m.section.id]]}
                    )
                }
            )
            if m.section.id in extra
            else m
            for m in merged
        ]
    excludes: dict[str, set[str]] = {}
    for p in repeats:
        excludes.setdefault(p.a.key, set()).add(p.b.key)
        excludes.setdefault(p.b.key, set()).add(p.a.key)
    first = spine if fits and goal_share > 0 else []
    chosen = (
        select_sections(merged, budget_s, config, excludes=excludes, required=required, first=first)
        if merged
        else set()
    )
    needs: list[CourseNeed] = []
    if outside and chosen:
        # A section another source's section teaches the basis of: that teacher goes in,
        # in place of weaker picks if need be, so a source placed late can still move.
        chosen, outcomes = cover_needs(merged, chosen, budget_s, config, outside, required=required, excludes=excludes)
        needs = _course_needs(outcomes, items)
    pinned_s = sum(it.section.duration_s for it in items if it.key in required)
    if pinned_s > budget_s * config.budget_tolerance:
        warnings.append(
            f"Your pinned sections take {round(pinned_s / 60)} min, longer than the playlist; "
            "they're all in it and nothing else is."
        )

    related: dict[str, list[CourseRef]] = {}
    for p in pairs:
        if p.relation in ("overlap", "repeat"):
            related.setdefault(p.a.key, []).append(p.b.ref())
            related.setdefault(p.b.key, []).append(p.a.ref())

    sequence = None
    if by_section and chosen and sources:
        # A curriculum, section by section: a chosen section moves ahead of one in another
        # course that needs what it teaches. `groups` maps a video to its course.
        placed = [
            Placed(
                key=it.key,
                source=it.lecture.analysis.video.video_id,
                section_id=it.section.id,
                start_s=it.section.start_s,
            )
            for it in items
            if it.key in chosen
        ]
        sequence = order_sections(placed, sources, [s.key for s in sources], similar)
    parts = course_parts(lectures, items, chosen, related, config, sequence=sequence)
    if fits:
        parts = [p.model_copy(update={"goal_fit": part_fit(p, items, fits)}) for p in parts]

    skipped: list[CourseRepeat] = []
    listed: set[str] = set()
    for p in repeats:  # closest pairs first: a section left out is listed once, with its closest match
        a_in, b_in = p.a.key in chosen, p.b.key in chosen
        if a_in != b_in:
            kept, left = (p.a, p.b) if a_in else (p.b, p.a)
            if left.key in listed:
                continue
            listed.add(left.key)
            skipped.append(CourseRepeat(section=left.ref(), covered_by=kept.ref(), reason=p.reason))
    skipped.sort(key=lambda r: (r.section.lecture, r.section.start_s))

    # 5. What's easy to miss.
    checklist: list[ChecklistItem] = []
    if items:
        progress("Writing what's easy to miss across the course")
        try:
            checklist, dropped = write_checklist(
                provider,
                items,
                lectures,
                chosen=chosen,
                model=model,
                shared=shared,
                budget_tokens=max(2000, context_tokens - 5000),
                retries=retries,
                goal=goal.strip(),
                fits=fits,
            )
            if dropped:
                warnings.append(f"Dropped {dropped} checklist point(s) that cited no section of the course.")
        except LLMError as exc:
            warnings.append(f"Couldn't write the checklist ({exc}).")

    return CoursePlan(
        id=plan_id,
        course_id=course_id,
        status=AnalysisStatus.DONE,
        progress="Done",
        budget_s=round(budget_s, 1),
        total_s=round(sum(p.duration_s for p in parts), 1),
        original_s=round(sum(lec.analysis.video.duration_s for lec in lectures), 1),
        analysis_ids=[lec.analysis.id for lec in lectures],
        parts=parts,
        repeats=skipped,
        pairs=[
            CoursePair(
                a=p.a.ref(),
                b=p.b.ref(),
                relation=p.relation,
                keep=p.keep,
                reason=p.reason,
                similarity=round(p.similarity, 3),
                a_in_playlist=p.a.key in chosen,
                b_in_playlist=p.b.key in chosen,
            )
            for p in pairs
        ],
        checklist=checklist,
        needs=needs,
        order="sections" if by_section else "lectures",
        warnings=warnings,
        llm=LLMInfo(provider=provider.name, models={"course": model}),
        elapsed_s=round(time.monotonic() - started, 1),
    )
