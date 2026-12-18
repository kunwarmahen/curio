import re

import pytest
from fastapi.testclient import TestClient

from curio_learn.analysis.idea import MATCH_AT, PER_VIDEO, youtube_query
from curio_learn.api.app import create_app
from curio_learn.domain import IdeaTurn
from curio_learn.errors import AnalysisError
from curio_learn.service import CurioService

from .conftest import FakeLLM, FakeMetadata, FakeTranscripts
from .test_course import VIDS, FakePlaylists, analyze
from .test_find import FakeSearch


class BlockEmbedder:
    """One dimension per outline block: a section matches only the same-numbered section of
    another video (cosine 1), and nothing else (0)."""

    name = "fake/blocks"

    def __init__(self):
        self.texts = 0

    def embed(self, texts, *, kind):
        self.texts += len(texts)
        out = []
        for t in texts:
            n = int(re.search(r"block (\d+)", t).group(1))
            v = [0.0] * 64
            v[n // 8] = 1.0
            out.append(v)
        return out


def make(settings, **kw):
    return CurioService(
        settings,
        llm=FakeLLM(kinds={0: "intro"}),
        metadata=FakeMetadata(),
        transcripts=FakeTranscripts(),
        playlists=FakePlaylists(),
        search=FakeSearch(),
        **kw,
    )


@pytest.fixture
def library(settings):
    service = make(settings, embedder=BlockEmbedder())
    ids = [analyze(service, v) for v in VIDS]
    return service, ids


def section(service, aid, n):
    return next(s.section for s in service.get(aid).sections if s.section.start_block == n)


def test_the_same_idea_is_found_in_other_videos_by_meaning(library):
    service, (a, b, c) = library
    part = section(service, a, 8)
    related = service.related_ideas(a, [part.id])
    assert related.search == "semantic" and related.videos_searched == 3
    assert related.idea == part.title and related.youtube_query == "concept8"
    assert related.here == []  # no other section of its own video is on the idea
    assert {s.analysis_id for s in related.elsewhere} == {b, c}
    for src in related.elsewhere:
        [m] = src.matches
        assert m.title == part.title and m.close and m.similarity >= MATCH_AT
        assert src.title == "Test Lecture" and src.courses == []
    # Every section was embedded once; asking again embeds nothing.
    seen = service.embedder.texts
    service.related_ideas(a, [part.id])
    assert service.embedder.texts == seen


def test_a_part_of_several_sections_and_intros_left_out(library):
    service, (a, b, _) = library
    first, second = section(service, a, 0), section(service, a, 8)
    related = service.related_ideas(a, [first.id, second.id])
    titles = {m.title for src in related.elsewhere for m in src.matches}
    assert second.title in titles
    assert first.title not in titles  # the intro of another video is never a match


def test_keyword_matching_without_embeddings(settings):
    service = make(settings)
    a, b = (analyze(service, v) for v in VIDS[:2])
    part = section(service, a, 16)
    related = service.related_ideas(a, [part.id])
    assert related.search == "keyword"
    [src] = related.elsewhere
    assert src.analysis_id == b and src.matches[0].title == part.title and src.matches[0].similarity == 1.0
    assert len(src.matches) <= PER_VIDEO and not any(m.close for m in src.matches)
    assert all(m.section_id != part.id for m in related.here)


def test_courses_are_named_and_bad_requests_refused(library):
    service, (a, _, _) = library
    url = "https://www.youtube.com/playlist?list=PLtestcourse01"
    service.queue_course(service.import_course(url, service.default_preferences()))
    related = service.related_ideas(a, [section(service, a, 8).id])
    assert all(src.courses == ["Test Course"] for src in related.elsewhere)
    with pytest.raises(AnalysisError, match="Pick a part"):
        service.related_ideas(a, ["nope"])
    with pytest.raises(KeyError):
        service.related_ideas("missing", ["S01"])


def test_explaining_reads_the_part_and_other_videos_and_cites_both(library):
    service, (a, b, c) = library
    part = section(service, a, 8)
    answer = service.explain_idea(a, [part.id])
    assert answer.question == f"Explain {part.title}"
    assert [s.position for s in answer.sources] == [1, 2, 3] and answer.sources[0].analysis_id == a
    first, second = answer.parts
    assert first.citations[0].analysis_id == a and first.citations[0].lecture == 1
    assert second.citations[0].analysis_id in {b, c} and second.citations[0].lecture == 3
    assert answer.outside_knowledge and any("Ignored 1 citation" in w for w in answer.warnings)
    prompt = service.llm.prompts[-1]
    assert "Source 1 (the part the learner is watching)" in prompt and "[1 | Source 1," in prompt
    # The part's own stretch of its video, not the whole transcript.
    shown = [int(n) for n in re.findall(r"^\[\d+ \| Source 1, \d+:\d+\] topic(\d+)", prompt, re.M)]
    assert shown and len(shown) < 300
    calls = len(service.llm.calls)
    assert service.explain_idea(a, [part.id]) == answer  # saved
    assert len(service.llm.calls) == calls
    follow = service.explain_idea(a, [part.id], "Why bytes?", [IdeaTurn(question=answer.question, answer="It merges.")])
    assert follow.question == "Why bytes?" and len(service.llm.calls) == calls + 1
    assert "Conversation so far" in service.llm.prompts[-1] and "Question: Why bytes?" in service.llm.prompts[-1]


def test_finding_videos_on_youtube_for_an_idea(library):
    service, _ = library
    found = service.find_idea_videos("Byte Pair Encoding")
    assert service.search.calls == [("Byte Pair Encoding explained", "any_video")]
    assert [c.id for c in found][:2] == ["vshort00001", "vlong000000"] and len(found) == 6
    assert all(c.kind == "youtube_video" and c.reason for c in found)
    assert "Goal: Understand Byte Pair Encoding" in service.llm.prompts[-1]
    assert service.find_idea_videos("byte pair  encoding") == found  # saved for the topic
    assert len(service.search.calls) == 1
    service.settings.youtube_searches_per_day = 1  # one search used today, by the idea
    with pytest.raises(AnalysisError, match="searched YouTube 1 times today"):
        service.find_curriculum("Build AI agents")


def test_youtube_query_falls_back_to_the_title():
    assert youtube_query([]) == ""


def test_api(library):
    service, (a, _, _) = library
    part = section(service, a, 8)
    with TestClient(create_app(service)) as client:
        r = client.get(f"/api/v1/analyses/{a}/ideas", params={"sections": part.id})
        assert r.status_code == 200 and len(r.json()["elsewhere"]) == 2
        assert client.get("/api/v1/analyses/missing/ideas", params={"sections": "S01"}).status_code == 404
        r = client.post(f"/api/v1/analyses/{a}/ideas/explain", json={"section_ids": [part.id]})
        assert r.status_code == 200 and r.json()["parts"][0]["citations"][0]["lecture"] == 1
        r = client.post("/api/v1/ideas/find", json={"topic": "BPE"})
        assert r.status_code == 200 and r.json()[0]["kind"] == "youtube_video"
        assert client.post("/api/v1/ideas/find", json={"topic": "  "}).status_code == 400
