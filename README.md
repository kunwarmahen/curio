<img src="web/public/favicon.svg" width="56" height="56" alt="">

# Curio

**Watch the parts of long videos that teach you the most.**

Paste a YouTube lecture, podcast or tutorial, and Curio reads its full transcript,
works out what each part teaches, and gives you a playlist of the parts worth your
time for *your* goal: what each one teaches, why it's worth watching, and what you
can safely skip. Click a part and the original video plays from that moment.

Curio also writes study notes, answers questions about the video with timestamps,
quizzes you, and keeps flashcards for review. To go deeper on one idea, it finds where
else your videos teach it, explains it from all of them, and looks for more on YouTube. Give it a whole YouTube playlist and it
does the same across every lecture of a course, leaving out what one lecture repeats
from another.

Don't know any videos yet? Say what you want to learn and Curio finds courses and
lectures on YouTube for it, then turns the ones you pick into one curriculum.

It runs on your own computer, with a local model through Ollama (your GPU) or with
Claude (an Anthropic API key). It never downloads video or audio.

- [Getting started](#getting-started)
- [Where to begin, and walkthroughs](#where-to-begin-and-walkthroughs)
- [Analyze a video](#analyze-a-video)
- [The video page](#the-video-page)
- [Flashcard review](#flashcard-review)
- [The overnight queue](#the-overnight-queue)
- [Courses](#courses)
- [Using it from your phone or another computer](#using-it-from-your-phone-or-another-computer)
- [Command line](#command-line)
- [Settings](#settings)
- [Good to know](#good-to-know)

## Getting started

### What you need

- **A model**, one of:
  - [Ollama](https://ollama.com) with a long-context model (default `qwen3.8-64k`;
    a 90-minute transcript is about 20k tokens), and ideally `nomic-embed-text`
    for searching long videos and courses.
    About 2.5–4 minutes per hour-long video on a 24 GB GPU.
  - An Anthropic API key (`claude-opus-5-5` by default). Faster; costs API credit.
- **Either** Podman 4.4+ (easiest: everything runs in one container) **or**
  Python 3.12+ with [uv](https://docs.astral.sh/uv/) and Node.js 20+.
- Internet access to YouTube. Videos need captions (manual or auto-generated).

### Start it with Podman (recommended)

```bash
cp .env.example .env    # optional: add ANTHROPIC_API_KEY, change models or settings
./curio.sh start        # builds the image the first time, then prints the addresses
```

Open **http://127.0.0.1:8470**. Ollama keeps running on your machine; the container
talks to it. It must listen on all interfaces (`OLLAMA_HOST=0.0.0.0` for the Ollama
service); `start` warns if the container can't reach it.

Day to day:

```bash
./curio.sh status       # is it running and healthy?
./curio.sh logs -f      # follow the log
./curio.sh stop         # stop it; your analyses are kept
./curio.sh build && ./curio.sh restart   # after updating Curio (wait until the queue is idle)
```

Your data lives in the Podman volume `curio-data`, so it survives restarts and
updates.

### Or run it directly

```bash
uv sync                                    # install
(cd web && npm install && npm run build)   # build the web app (again after updating)
uv run curio api                           # → http://127.0.0.1:8470
```

This keeps its data in `data/curio.db`, separate from the container's.

## Where to begin, and walkthroughs

**Don't know any videos to start with?** While your library is empty, the first page
opens with **Don't know where to start?**: say what you want to learn, in your own
words ("Python for data analysis, from zero, with practice"), and press **Find on
YouTube**. In about half a minute Curio lists courses (playlists) and long lectures on
it, each with its channel, length and why it's worth watching. Tick the ones you like
and press **Make the curriculum**: they join your library, their lectures are queued for
tonight, and the curriculum's page builds one playlist from them, from the basics up.
To start sooner, open the Queue and analyze the first lecture now.

**Something new, when your videos are about other things?** Once you have videos, the
first page has **Learn something new** under the link field: the same search, YouTube
only, so your library on other topics doesn't get in the way. To mix what you have
with what YouTube has, use **Plan a curriculum** on the Courses page instead: there
**Suggest** looks through your library and **Find on YouTube** adds courses you don't
have, side by side (see [Curricula](#curricula)).

**Walkthroughs.** A first visit offers a two-minute tour. Every tour stays in the menu
under **Walkthroughs**, to take again whenever you like: getting started, the first
page, your videos, a video's page, the Courses page, a course's page, a curriculum, the
queue, the GPU page, flashcard review, and using Curio from your phone. **Tour the
whole site** takes them all in one go. A tour goes to each page and puts a highlighter
ring round the part it explains, opening tabs and folds as it goes; it uses your own
videos and courses and changes nothing. A tour with nothing to show yet (no video
analyzed, say) says so and moves on; each one can also be read as text on the
Walkthroughs page. Which tours you've taken is remembered per device.

## Analyze a video

On the first page, paste a YouTube link and choose **what you're watching for**:

| Goal | Picks |
|---|---|
| General | The most important ideas, balanced between foundations and examples |
| Beginner | Clear foundations and definitions first, especially what the rest of the video builds on; intros and recaps can help |
| Technical | Implementation, architecture, code and demos |
| Executive | Strategy, trade-offs, decisions and conclusions, in less time |
| Deep dive | Advanced ideas and expert detail; a longer playlist |

Under **Describe your own goal or set a watch time** you can say what you want in
your own words ("I want to understand how GEPA works; skip the course logistics")
and set how many minutes you have. If you say what you already know ("I've built a few
agents; what might I have missed?"), Curio skips plain explanations of that but keeps
the parts that give what you ask for, even on a familiar topic. Without a watch time,
Curio picks about a third of the video.
Your choice is remembered for next time, on every device.

Then either:

- **Find the best parts**: analyze now (a few minutes with a local model), or
- **Queue for later**: analyze it tonight, when your GPU is free (see
  [The overnight queue](#the-overnight-queue)).

A video you've already analyzed with the same goal opens straight away.

## The video page

**The watch map** shows the whole video as one line: strong yellow is essential,
fainter is recommended or optional, hatched is safe to skip. Essential parts are
always in your playlist; a part that scored as essential but didn't fit your watch
time is shown as recommended, and "How it was scored" says so. The very best parts
(scored 95 or more) go in first, as long as together they take at most half your watch
time. Among the rest, a part that the best parts build on wins a close call, so the
basics they assume come along. Your playlist is
underlined and a red line shows where playback is. Click any stretch to play it.

**Your playlist** sits beside the player. Each part says what you'll learn and why
it's worth watching; parts play one after another and stop at their end. Tick a
part as watched, or let it be ticked when it finishes.

**Edit the playlist** lists every part of the video. Tick the ones you want,
including parts Curio left out, and save. A switch flips between **Yours** and
**Curio's picks**.

Below the player:

- **Notes**: study notes on your playlist, the whole video or parts you choose:
  summary, key takeaways, notes by section, definitions and what to do next. Every
  point links to the moment it's said. Download them as Markdown. About a minute per
  20 minutes of video with a local model.
- **Quiz and flashcards**: a multiple-choice quiz and a deck of flashcards. After you
  check your answers, each question shows the right answer, why, and the moment that
  explains it.
- **Ask the video**: ask anything ("Explain the method at 23 minutes", "Where is X
  explained?", "Compare A and B"). Answers link to the moments they come from.
  Anything from general knowledge rather than the video is shown separately, marked
  "Not from the video". Follow-up questions know what you asked before. The first
  question takes about 40 s with a local model, follow-ups 5–10 s.
- **More to watch**: good parts that didn't fit your time.
- **Safe to skip**: what was left out, and why (intros, housekeeping, sponsor reads,
  repeats).
- **How it was scored**: every part's ratings and each adjustment, with its reason.

### More on this idea

Under the part playing, **More on this idea** helps you go deeper on what it teaches
(say, byte pair encoding in Stanford's CS336):

- **In your other videos**: sections of every video you've analyzed that teach the
  same idea, best first, with the courses they belong to ("Let's build the GPT
  Tokenizer: Byte Pair Encoding (BPE) Algorithm Walkthrough", a **close match**).
  **Also in this video** lists the video's other parts on it. Click one to play it
  right there; a part of another video says so, with a way back. Curio matches by
  meaning (with `nomic-embed-text`; by shared words without it). The first search
  takes a few seconds; after that it's instant. No model is used.
- **Explain it with my videos**: Curio reads the part and the matching sections of up
  to five other videos and explains the idea step by step: what it is, how it works,
  why it matters and its limits, saying what each video adds. Every point links to the
  moment it comes from; anything from general knowledge is marked **Not from your
  videos**. Then ask follow-up questions about the idea. About half a minute with a
  local model; the first explanation is kept.
- **Find more on YouTube**: one search for videos that explain the idea (edit the
  words first if you like), ranked with a reason each. **Analyze now** or **Queue for
  tonight** adds one with the goal "Understand <the idea>". It counts toward the same
  10 searches a day as finding courses, and results are kept for a week.

It works the same on a course page, for the course part playing.

## Flashcard review

The first page shows how many cards are due; **Review now** (or **Review flashcards**
in the menu) goes through them from all your videos and courses. Grade each card
**Forgot** (back in 10 minutes), **Remembered** or **Easy** (keys 1, 2, 3). Cards you
know come back after longer and longer gaps: 1, 3, 7, 16, 35, then 90 days.

## The overnight queue

**Queue for later** adds a video to a queue that Curio works through at night, so
analysis never competes with your own GPU work:

- It runs between **1 AM and 7 AM** local time, one video at a time, oldest first.
- It starts a video only while the GPU is idle: under 20% busy and no other
  program's model loaded in Ollama.
- If you start using the GPU while a video is being analyzed, Curio pauses it within
  about a minute and puts it back in the queue. When it runs again, it carries on where
  it stopped; finished work isn't lost.
- After each video it also writes the notes and a quiz with flashcards for your
  playlist, so they're ready in the morning.

The **Queue** page (in the menu) shows what's waiting and why it's waiting. You can
start a video now, remove it, or give every waiting video your current goal.

Outside the queue hours, **Analyze all now** runs everything waiting without waiting
for the night. A course page does the same for just that course's waiting lectures.
They still run one at a time, each when the GPU is free, so starting them is safe
while you train: they wait until the GPU is idle. **Wait for the queue hours
instead** puts them back on the night schedule. (A single video's **Analyze now**
starts right away and doesn't check the GPU.) The
container (or `curio api`) has to be running at night for the queue to work.

### Who is using the GPU

The **GPU** page (in the menu) shows what's on the GPU right now and refreshes every
5 seconds:

- the card: how busy it is, memory used, temperature, power and fan;
- every program on it, biggest first: its memory, how busy it keeps the GPU, how long
  it has run, what started it (a service such as Ollama, an app such as VS Code,
  "Started from VS Code" for a script run in its terminal, or a container), and its
  command line;
- the models Ollama has loaded, whether each is one of Curio's, and when Ollama will
  unload it if nothing uses it;
- **Programs using Ollama**: Ollama can't say who asked for a model, so Curio lists
  the programs that open a connection to it, such as a script or another container
  ("sarathi-dvara container"). A program connects only while it sends a request, so
  the list keeps each one seen in the last 15 minutes while the page was open, with
  when it was last seen;
- what Curio itself is doing.

Command-line arguments that look like secrets (a token, key, password…) are hidden,
but the page is open to anyone who can open Curio. In Podman, naming the programs
needs the host's process list: `curio.sh` shares it whenever the GPU check is on. Set
`CURIO_GPU_PROCESSES=0` and restart to turn that off; the page then shows only the
card and Ollama's models. A container started with a plain `podman run` shows as
"Container" plus its id and main command; one run by a systemd unit shows its name.

## Courses

Paste a **playlist** link (`youtube.com/playlist?list=…`) on the first page, or use
**Add the whole playlist as a course** when a video link belongs to one. Curio lists
the lectures, puts them in lecture order, and queues the ones not analyzed yet with
your goal, so a course is usually ready the next morning. You can also make a course
from videos you've already analyzed (**Make a course from videos you've analyzed**
on the Courses page).

On the course page, **Build the course playlist** picks the best parts across all
the analyzed lectures for one length (about 15 minutes per lecture by default). It
leaves out sections that another lecture teaches again, and plays everything in
lecture order in one player. When the last queued lecture of a course finishes
overnight, the playlist is rebuilt by itself.

- **The course map** shows every lecture as one line, with the playlist's parts
  highlighted and left-out repeats hatched.
- **Edit the playlist** lists every section of every lecture, with Curio's picks
  marked. Tick what you want and save; switch between **Yours** and **Curio's picks**,
  or go back to Curio's. Parts you keep stay marked as watched.
- **Pin** a section in the editor to keep it in Curio's picks every time the playlist
  is built; Curio fills the rest of the time around your pins and leaves out
  sections that repeat them. Pins count from the next build (**Build again with this
  length**).
- **Building again prefers what you haven't watched**: sections in parts you marked
  watched count for less, so new material comes first (a very strong one can still
  stay), and your watched marks carry over to the new parts.
- **Easy to miss**: 8–12 points from the course that matter for your goal, each
  linked to the lecture moment that teaches it.
- **Quiz and flashcards**: a quiz on every part of the course playlist (yours, if
  you made one) and flashcards, including one for each "easy to miss" point. About a
  minute per lecture with a local model.
- **Ask the course**: questions answered from every lecture at once, saying which
  lecture says what. Name a lecture ("in lecture 6…", "the guest lecture") to look
  there first. The example questions use the course's own lecture titles.
- **Repeats**: every pair of similar sections Curio compared across lectures, and
  whether it judged them a repeat (watch one), an overlap (each adds something) or
  different, with why.
- **Lectures**: each lecture's state (analyzed, queued, failed…), arrows to put them
  in your own order, the playlist length, and **Build again with this length** (**Build
  it again** when lectures have been analyzed since). Reordering changes the
  playlist straight away; building again also redoes which of two repeated sections
  is kept.

**Learning paths.** With two or more courses, **Combine courses into a learning path**
on the Courses page joins them, in the order you pick, into one course, and
everything above works across them.

## Curricula

A curriculum is one goal ("build AI agents: tool use, memory, RAG and evaluation")
across courses *and* single videos from your library. On the Courses page, open **Plan a curriculum**, say what you want to
learn and press **Suggest**: Curio reads your library and ticks what helps, with a
reason for each (a few seconds with a local model). Untick or add what you like (or
press **Pick them myself** to skip the suggestions), choose an order, and **Make the
curriculum**.

**Find on YouTube** looks for courses and long lectures you don't have yet: up to 8
playlists and 4 videos, each with its channel, lectures, length and why it's worth
adding (about half a minute). Each title opens on YouTube so you can look first.
Nothing is ticked for you. What you tick joins your library when you make the
curriculum, and its lectures are queued for tonight's analysis; the curriculum fills
in as they're analyzed. Curio judges what it finds by titles, channels and lecture
lists only, so a well-known teacher or university ranks well and a good small channel
may not.

To keep YouTube from blocking your computer, finding is kept light: two searches and
a look at the top playlists' lecture lists, never their captions. A goal's results are
reused for a week, Curio searches at most 10 times a day, and if YouTube starts
limiting requests it stops and says so. Queuing a course's lectures also pauses
between them and stops at the first sign of a block.

- **Whole lectures** (the default): each lecture or video plays through. Curio first
  puts what you picked in order from introductory to advanced, judging by titles and
  descriptions (MIT's "Introduction to Deep Learning" before a course on agents,
  whatever order your library lists them in). Then a video that
  a course needs goes just before the first lecture that needs it (Karpathy's LLM
  talk before CS329Z's first lecture, 3Blue1Brown's neural networks before "LLMs for
  Agent Builders"). Curio matches what a lecture needs to what a video teaches by
  meaning, not just words ("LLMs" and "large language models" are the same thing); each course keeps its own lecture order;
  anything nothing needs keeps its place in that order. **Why this order** on the
  curriculum's page says what moved and why.
- **Section by section**: sections from different lectures interleave when one needs
  what another teaches. Each course still keeps its order.

In either order, when a section in your playlist builds on something another source
teaches, the section that teaches it goes in too, even if a slightly weaker pick has
to make room (never one you pinned, and never more than about a tenth of the
playlist). **What builds on what**, on the curriculum's page, lists what was added
for which section, what made room for it, and any need that wasn't taught, and why.
A short playlist (two hours of a long course, say) keeps its strongest parts rather
than trade them for a foundation; give it more time and the foundations go in. While a part plays, **Builds on** links to the section that teaches its basis,
and **In the playlist because** (or **Lays the ground for**) names the sections that
need it.

The playlist is picked for the curriculum's goal, not only by how good each section is
in its own video. On the first build Curio rates every section against the goal
(central, supporting or off the goal's path) and then chooses the **key sections**:
the clearest one for each idea the goal names, with the ideas it can't do without
first. It then checks its choice: every idea your goal names, and every lecture with
central sections, should have a key section. Key sections go in first, whatever their
length, and a short playlist drops the last ideas rather than the long sections; then
the central ones; sections off the goal's path only fill time that's left. A 1-hour
"deep learning from the math up" playlist then has vectors, matrices, gradient
descent, backpropagation, the chain rule, micrograd and self-attention instead of
Cramer's rule and PyTorch internals. The rating takes a few minutes with a local
model on a 40-lecture curriculum, once: building again at another length reuses it,
and a lecture added later is rated when the next build needs it. A part that is one of
the key sections shows ★ **Key to your goal** in the playlist; while a part plays, and
in **Edit the playlist**, each section says how it fits the goal. The checklist (Easy
to miss) is written for the goal too. Write the goal as what you want to be able to
do, and name the ideas you want and how: "Understand deep learning from the math up:
linear algebra, how neural networks learn, and building them in code" gets each of
those checked, while "Build AI agents" leaves the choice of ideas to the model. The
rating can only follow what the goal says. Once you've ticked the courses and videos,
**Suggest a fuller goal** names the ideas from what they teach ("Build AI agents: LLM
fundamentals, ReAct reasoning, tool use, RAG, memory, …"). Each course or video counts
once, however many lectures it has, so a topic only one video covers still gets
named, and what a ticked source teaches beyond your goal is left out. Press **Use it** to take it, or edit it first. On a curriculum's page, **Change the goal** does the same for a
curriculum you already have. A new goal is rated again on the next build: a few
minutes with a local model on a large curriculum.

A new curriculum has no playlist yet: press **Build the course playlist** on its page.
Every build first puts the lectures in order. You can switch the order on the
curriculum's page any time, then press **Build again with this length**.
Curio also leaves out what you've **already watched anywhere**, in a video's own
playlist or any course. Everything a course has works for a curriculum too: the course
playlist, pins, your own playlist (which follows the section-by-section order too),
the checklist, Ask, quiz and flashcards. Lectures of a chosen course that were never
analyzed are queued for tonight; one analyzed for another goal is used as it is.
Moving a lecture by hand keeps your order until you press **Let Curio order them**.
**Order them again** puts a curriculum in order from scratch, introductory first: use
it on a curriculum made before Curio ordered by level.

## Using it from your phone or another computer

Curio listens on your whole local network and prints the address when it starts
(for example `http://192.168.1.44:8470`). Open that on your phone; everything,
including your goal and playlists, is shared between devices.

- If a firewall is on, allow the port from your network only, for example
  `sudo ufw allow from 192.168.1.0/24 to any port 8470 proto tcp`.
- **There is no login.** Anyone who can reach the port can use Curio (your GPU or
  your API credit) and see everything in it. Use it only on networks you trust and
  never forward the port to the internet. To keep it on this computer only, set
  `CURIO_BIND=127.0.0.1` (Podman) or run `uv run curio api --host 127.0.0.1`.

### Running it on another machine

Curio can run on a small always-on machine and still use Ollama on your GPU computer.
`./curio.sh deploy` builds the image here, copies this folder and the image to the
other machine over SSH (it needs Podman and rsync), and restarts Curio there. If Curio
there is in the middle of an analysis, it's left running on the old version; restart
it when it's idle, or deploy with `--force`.

```bash
./curio.sh deploy asus-aspire     # or set CURIO_DEPLOY_HOST=asus-aspire in ./curio.local
```

Each machine keeps its own settings for `curio.sh` in `./curio.local` (one
`NAME=value` per line, not part of the code). On a machine without a GPU, point Curio
at the GPU computer's Ollama, which must listen on all interfaces:

```bash
CURIO_OLLAMA_URL=http://192.168.1.44:11434
CURIO_GPU_CHECK=0
CURIO_RESTART=always   # start again after a reboot (needs podman-restart.service)
```

The overnight queue there can't see the GPU computer's utilization. It still waits
while another program has a model loaded in Ollama, but not for other GPU work, such
as training.

To move your data, back it up on one machine and restore it on the other:

```bash
./curio.sh backup curio.db                     # works while Curio runs
scp curio.db asus-aspire:curio/
ssh asus-aspire 'cd curio && ./curio.sh stop && ./curio.sh restore curio.db && ./curio.sh start'
```

`restore` checks the backup and keeps the database it replaces in the volume as
`curio.db.before-restore`.

## Command line

Everything is also available from the terminal (with Podman, `./curio.sh analyze` and
`./curio.sh queue` run these inside the container):

```bash
uv run curio analyze "<youtube url>" --profile technical --objective "how GEPA works" --minutes 20
uv run curio notes <analysis id> --scope playlist --out notes.md
uv run curio ask <analysis id> "Where does the speaker explain GRPO?"
uv run curio quiz <analysis id> --scope video
uv run curio queue "<youtube url>"           # add to tonight's queue
uv run curio queue                           # show the queue (--remove <id> to take one out)
uv run curio course "<playlist url>"         # add a course
uv run curio course <course id> --build --minutes 120
uv run curio check-claude                    # check an Anthropic key with one tiny request
uv run curio relabel                         # after an update that changes labels: relabel saved analyses (no model calls)
```

`analyze` uses your saved goal unless you pass `--profile` or `--objective`, prints the
playlist, and `--json out.json` saves the full analysis. `--force` analyzes again.
With Podman, run any other command inside the container, for example
`podman exec curio curio relabel`.

## Settings

Settings go in `.env` (see `.env.example`); the container picks them up on restart.

| Setting | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | use Claude instead of the local model |
| `CURIO_LLM_PROVIDER` | `auto` | `auto` picks Claude when a key is set, otherwise Ollama |
| `CURIO_OLLAMA_DEFAULT_MODEL` | `qwen3.8-64k` | local model |
| `CURIO_ANTHROPIC_DEFAULT_MODEL` | `claude-opus-5-5` | Claude model |
| `CURIO_LLM_MODEL_OUTLINE` / `_EVALUATE` / `_NOTES` / `_ASK` / `_STUDY` / `_COURSE` | — | a different model for one task |
| `CURIO_EMBED_MODEL` | `nomic-embed-text` | embedding model for searching long transcripts and courses; empty = keyword search only |
| `CURIO_QUEUE_HOURS` | `1-7` | when the queue runs (`22:30-6` crosses midnight; empty = whenever the GPU is idle) |
| `CURIO_QUEUE_GPU_BUSY_PERCENT` | `20` | GPU use at which the queue waits |
| `CURIO_QUEUE_PREPARE` | `true` | also write notes and a quiz after each queued video |
| `CURIO_BUDGET_FRACTION` | `0.30` | default playlist length as a share of the video (10–35 min) |
| `CURIO_YOUTUBE_SEARCHES_PER_DAY` | `10` | how often **Find on YouTube** may search in a day |
| `CURIO_YOUTUBE_SEARCH_CACHE_DAYS` | `7` | how long a goal's YouTube results are reused |
| `CURIO_IMPORT_PAUSE_S` | `2` | pause between lectures when a course's lectures are checked and queued |
| `CURIO_TRANSCRIPT_LANGUAGES` | `en,en-US,en-GB` | caption languages to look for |
| `CURIO_OLLAMA_NUM_CTX` | `32768` | context size for the local model |
| `CURIO_WEIGHT_*` | 30/20/20/15/15 | how much educational value, novelty, practical value, depth and relevance count |

For the container: `CURIO_PORT` (`8470`), `CURIO_BIND` (`0.0.0.0`), `CURIO_VOLUME`
(`curio-data`), `CURIO_OLLAMA_URL` (Ollama as the container sees it), `CURIO_GPU_CHECK`
(on when the NVIDIA CDI spec exists) and `CURIO_GPU_PROCESSES` (`1`: let the GPU
page name the programs on the GPU).

## Good to know

- **Captions are required.** Videos without captions can't be analyzed. Curio reads
  captions through unofficial YouTube endpoints, and YouTube may block a computer
  that makes very many requests. A block lasts hours to a day; Curio stops asking when
  it sees one.
- **Some videos won't play inside Curio** because their owner turned off embedding.
  They're still analyzed; the player shows a link to that moment on YouTube instead.
- **Picks vary a little** between two analyses of the same video, and judgments like
  "this repeats that lecture" are the model's opinion. Every pick shows its reasons,
  and you can always edit the playlist.
- **Section starts are exact to a caption line**, so on auto-captions a part can
  start a few words early.
- **The GPU check needs an NVIDIA GPU.** Elsewhere the queue goes by the hours and
  Ollama's loaded models only. In Podman it needs the NVIDIA CDI spec
  (`sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml`).
- **A lecture analyzed for a different goal** can be used in a course meanwhile; the
  course page says so and queues it again for the course's goal.

## For developers

How Curio works inside, the API and the data model are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md); what's been built, measured and what's
next is in [docs/PROGRESS.md](docs/PROGRESS.md).

```bash
uv run pytest                  # offline: the model, YouTube and metadata are faked
uv run ruff check src tests
uv run curio api               # then, in another terminal:
cd web && npm run dev          # http://localhost:5173, proxies /api to port 8470
```

The Python package is `curio_learn` because a top-level `curio` module collides with
the [curio](https://github.com/dabeaz/curio) async library; the app and CLI are still
called `curio`.
