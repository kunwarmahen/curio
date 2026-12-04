import pytest
from fastapi.testclient import TestClient

from curio_learn.api.app import create_app
from curio_learn.domain import CurriculumSource, LectureState
from curio_learn.errors import AnalysisError, RateLimited
from curio_learn.ingestion.search import SearchResult, blocked
from curio_learn.service import CurioService, search_query

from .conftest import FakeLLM, FakeMetadata, FakeTranscripts
from .test_course import VIDS, FakePlaylists, analyze


class FakeSearch:
    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.fail = False

    def search(self, query, kind, limit):
        self.calls.append((query, kind))
        if self.fail:
            raise RateLimited("YouTube is limiting this computer; try searching again tomorrow.")
        if kind == "playlist":
            return [
                SearchResult(kind="playlist", id=f"PLfoundcourse{i:02d}", title=f"Agents course {i}") for i in range(10)
            ]
        return [
            SearchResult(kind="video", id="vshort00001", title="A short", duration_s=300),
            *(
                SearchResult(kind="video", id=f"vlong{i:06d}", title=f"Agents lecture {i}", duration_s=3600, views=10)
                for i in range(6)
            ),
        ]


@pytest.fixture
def service(settings):
    return CurioService(
        settings,
        llm=FakeLLM(),
        metadata=FakeMetadata(),
        transcripts=FakeTranscripts(),
        playlists=FakePlaylists(),
        search=FakeSearch(),
    )


def test_search_words_come_from_the_goal_itself():
    assert search_query("Understand generative AI: from networks to agents: backprop") == "Understand generative AI"
    assert search_query("Generative AI — neural networks, transformers") == "Generative AI"
    assert search_query("Build AI agents") == "Build AI agents"
    assert blocked("ERROR: Sign in to confirm you’re not a bot") and blocked("HTTP Error 429: Too Many Requests")


def test_finding_courses_on_youtube_is_ranked_capped_and_reused(service):
    found = service.find_curriculum("Build AI agents: tool use, memory")
    assert service.search.calls == [("Build AI agents course", "playlist"), ("Build AI agents lecture", "video")]
    kinds = [c.kind for c in found]
    assert kinds.count("youtube_playlist") == 8 and kinds.count("youtube_video") == 4  # at most 8 and 4
    assert "vshort00001" not in {c.id for c in found}  # too short to be a lecture
    first = found[0]
    assert first.suggested and first.reason and first.detail == "Uni · 3 lectures · 1.0 h"
    # The same goal again: the saved results, no new search.
    assert service.find_curriculum("Build AI agents: tool use, memory") == found
    assert len(service.search.calls) == 2


def test_the_model_picks_and_orders_what_is_shown(service):
    service.llm.found = ["r9", "r2", "r99"]  # a video first, a playlist, an id that doesn't exist
    found = service.find_curriculum("Build AI agents")
    assert [c.id for c in found] == ["vlong000000", "PLfoundcourse01"]


def test_searches_are_capped_per_day_and_a_block_stops_at_once(service):
    service.settings.youtube_searches_per_day = 1
    service.find_curriculum("Build AI agents")
    with pytest.raises(AnalysisError, match="searched YouTube 1 times today"):
        service.find_curriculum("Learn Kubernetes")
    service.settings.youtube_searches_per_day = 5
    service.search.fail = True
    with pytest.raises(RateLimited):
        service.find_curriculum("Learn Rust")
    service.search.fail = False
    service.find_curriculum("Learn Rust")  # nothing was saved for it while blocked
    assert service.search.calls[-1] == ("Learn Rust lecture", "video")


def test_what_the_library_has_is_not_found_again(service):
    course_id = service.import_course(
        "https://www.youtube.com/playlist?list=PLfoundcourse00", service.default_preferences()
    )
    assert course_id
    found = service.find_curriculum("Build AI agents")
    assert "PLfoundcourse00" not in {c.id for c in found}


def test_a_curriculum_from_what_was_found_imports_and_queues_it(service):
    a = analyze(service, VIDS[0])
    sources = [
        CurriculumSource(kind="video", id=a),
        CurriculumSource(kind="youtube_playlist", id="PLfoundcourse03", title="Agents course 3"),
        CurriculumSource(kind="youtube_video", id="vlong000002", title="Agents lecture 2", duration_s=3600),
    ]
    assert "Course: Agents course 3" in _fuller_prompt(service, sources)
    cid = service.create_curriculum("Build agents", sources)
    course = service.course(cid)
    assert {lec.video_id for lec in course.lectures} == {*VIDS, "vlong000002"}
    found_course = next(c for c in service.repo.list_courses() if c["playlist_id"] == "PLfoundcourse03")
    assert not found_course["importing"]  # the curriculum queues its lectures
    assert set(service.curriculum_missing(cid)) == {VIDS[1], VIDS[2], "vlong000002"}
    service.queue_course(cid)
    states = {lec.video_id: lec.state for lec in service.course(cid).lectures}
    assert states["vlong000002"] is LectureState.QUEUED and states[VIDS[0]] is LectureState.READY


def test_queueing_stops_when_youtube_blocks(service):
    calls = []

    def limited(video_id):
        calls.append(video_id)
        raise RateLimited("YouTube is rate-limiting requests; try again later.")

    course_id = service.import_course(
        "https://www.youtube.com/playlist?list=PLtestcourse01", service.default_preferences()
    )
    service.metadata.get_metadata = limited
    service.queue_course(course_id)
    assert len(calls) == 1  # not once per lecture
    course = service.course(course_id)
    assert all("rate-limiting" in lec.error for lec in course.lectures) and not course.importing


def test_api_find(service):
    with TestClient(create_app(service)) as client:
        r = client.post("/api/v1/curricula/find", json={"goal": "Build AI agents"})
        assert r.status_code == 200 and r.json()[0]["kind"] == "youtube_playlist"
        service.settings.youtube_search_cache_days = 0
        service.search.fail = True
        r = client.post("/api/v1/curricula/find", json={"goal": "Build AI agents"})
        assert r.status_code == 429 and r.json()["detail"]["code"] == "rate_limited"


def _fuller_prompt(service, sources):
    service.fuller_goal("Build agents", sources)
    return service.llm.prompts[len(service.llm.calls) - 1 - service.llm.calls[::-1].index("FullerGoalOut")]
