import { useSyncExternalStore } from 'react'

/** Where a step happens: a page path, or the newest analyzed video, or a course with
 *  its playlist built (looked up when the step starts). */
export type Where = string | { find: 'video' | 'course' | 'curriculum' }

export interface TourStep {
  /** The page to show; omitted, the step stays on the page the step before it showed. */
  at?: Where
  /** The element to point at: its data-tour attribute, or several as 'a|b' (the first
   *  on the page wins). Omitted, the card stands alone. */
  target?: string
  /** Press the element first (a tab, so its panel shows); a closed fold is opened anyway. */
  click?: boolean
  title: string
  body: string
  /** Said instead when the page or the element isn't there (an empty library, say). */
  missing?: string
}

export interface Tour {
  id: string
  title: string
  blurb: string
  steps: TourStep[]
}

const VIDEO: Where = { find: 'video' }
const COURSE: Where = { find: 'course' }
const CURRICULUM: Where = { find: 'curriculum' }
const NO_VIDEO = 'You have no analyzed video yet. Analyze one and take this tour again.'
const NO_COURSE = 'None of your courses has its playlist built yet. Once one has, take this tour again.'
const NO_CURRICULUM = 'You have no curriculum yet. Plan one on the Courses page and take this tour again.'

export const TOURS: Tour[] = [
  {
    id: 'start',
    title: 'Getting started',
    blurb: 'What Curio does, where to begin when you know no videos, and where everything is.',
    steps: [
      {
        at: '/',
        title: 'Welcome to Curio',
        body:
          'Curio watches long videos for you. It reads the whole transcript of a lecture, talk or podcast and ' +
          'builds a short playlist of the parts that teach the most, for what you want to learn. This tour takes ' +
          'about two minutes. Leave it any time: every walkthrough stays in the menu, under Walkthroughs.',
      },
      {
        target: 'start|new',
        title: 'Something new to learn? Start here',
        body:
          'Say what you want to learn and press Find on YouTube. Curio finds courses and long lectures on it and ' +
          'says why each is worth watching. Tick the ones you like and make a curriculum: their lectures are ' +
          'analyzed tonight, and the next morning you have one playlist, from the basics up. It works the same ' +
          'whether your library is empty or full of other topics.',
      },
      {
        target: 'analyze',
        title: 'Or paste a link you have',
        body:
          'Paste a YouTube video and press Find the best parts. A playlist link becomes a whole course. The ' +
          'tour of this page says more.',
      },
      {
        target: 'menu',
        title: 'Everything else is in the menu',
        body:
          'Your videos and courses, the overnight queue, the GPU, the flashcards due today, and Walkthroughs: a ' +
          'tour of every page, or of the whole site in one go.',
      },
    ],
  },
  {
    id: 'home',
    title: 'The first page',
    blurb: 'Giving Curio a video or a playlist, saying what you watch for, and queuing for the night.',
    steps: [
      {
        at: '/',
        target: 'analyze',
        title: 'Paste a YouTube link',
        body:
          'A video: press Find the best parts and Curio reads its transcript, a few minutes for an hour of video ' +
          'with a local model. A playlist: it becomes a course, and its lectures are queued. A video that is part ' +
          'of a playlist offers to add the whole playlist.',
      },
      {
        target: 'later',
        title: 'Queue for later',
        body:
          'Saves the video for the night, when the computer is free. Curio analyzes the queue one video at a ' +
          'time, with its notes and quiz.',
        missing: 'For a playlist link Curio always queues the lectures, so this button only shows for a single video.',
      },
      {
        target: 'goal',
        title: 'What you are watching for',
        body:
          'The same lecture makes a different playlist for a beginner, for an expert or for a quick overview. ' +
          'Curio remembers your choice for next time, on every device.',
      },
      {
        target: 'more-options',
        click: true,
        title: 'Your own goal and a watch time',
        body:
          'Say what you want in your own words ("understand how prompt optimizers work, skip the logistics") and ' +
          'how long you want to watch. A video you analyzed for the same goal opens straight away; tick Analyze ' +
          'again to redo it.',
      },
      {
        target: 'start|new',
        title: 'Learn something new',
        body:
          'For a topic none of your videos cover (or when you have none yet): this box finds courses and lectures ' +
          'on YouTube for what you want to learn, and the ones you tick become a curriculum. Your library is left ' +
          'out of it; to mix the two, use Plan a curriculum on the Courses page.',
      },
      {
        target: 'recent',
        title: 'Recently analyzed',
        body:
          'The last videos you analyzed, each with its watch map, and links to all your videos and courses. ' +
          'Flashcards due today and what the queue is doing show up above it.',
      },
    ],
  },
  {
    id: 'videos',
    title: 'Your videos',
    blurb: 'Everything you have analyzed, in one list.',
    steps: [
      {
        at: '/videos',
        target: 'videos',
        title: 'Every video you have analyzed',
        body:
          'Newest first, each with its watch map: the filled parts are what Curio picked for you, so you can see ' +
          'at a glance how much of a video is worth your time. Open one to watch its playlist.',
        missing: 'Nothing here yet. Videos you analyze appear here.',
      },
    ],
  },
  {
    id: 'video',
    title: 'A video’s page',
    blurb: 'The watch map, your playlist, notes, quiz, questions, and more on any idea.',
    steps: [
      {
        at: VIDEO,
        target: 'map',
        title: 'The watch map',
        body:
          'The whole video as a strip: the parts Curio picked for your goal are filled in, the rest is what you ' +
          'can skip. Click anywhere on it to play that part.',
        missing: NO_VIDEO,
      },
      {
        target: 'summary',
        title: 'How much time it saves',
        body:
          'How long the playlist is next to the whole video, and about how much of what the video teaches it ' +
          'covers. That share is the model’s estimate, not a measurement.',
        missing: NO_VIDEO,
      },
      {
        target: 'player',
        title: 'Play the picks one after another',
        body:
          'Press a part to play it: when it ends the next one starts. Next to the video Curio says what you will ' +
          'learn from the part and why it was picked. You can pin a moment to come back to.',
        missing: NO_VIDEO,
      },
      {
        target: 'player',
        title: 'More on this idea',
        body:
          'While a part plays, the fold under the player finds the same idea in your other videos, explains it ' +
          'from all of them with a link to each moment, and can look on YouTube for more videos on it.',
        missing: NO_VIDEO,
      },
      {
        target: 'playlist',
        title: 'Your playlist',
        body:
          'The parts in order, with what each teaches; ticks show what you have watched. Edit the playlist adds ' +
          'or drops parts, and Curio keeps both your version and its own.',
        missing: NO_VIDEO,
      },
      {
        target: 'overview',
        title: 'What the video covers',
        body: 'A short overview and its key ideas, to decide quickly whether the video is for you.',
        missing: NO_VIDEO,
      },
      {
        target: 'tab-notes',
        click: true,
        title: 'Notes',
        body:
          'Study notes for the parts you choose, written from the transcript, with links to the moments they ' +
          'come from. Download them as Markdown.',
        missing: NO_VIDEO,
      },
      {
        target: 'tab-practice',
        click: true,
        title: 'Quiz and flashcards',
        body:
          'A quiz on what the playlist teaches, and flashcards that come back on Review flashcards when they are due.',
        missing: NO_VIDEO,
      },
      {
        target: 'tab-ask',
        click: true,
        title: 'Ask the video',
        body:
          'A question answered from the transcript, each point linked to the moment it comes from. What the ' +
          'model adds from its own knowledge is marked as such.',
        missing: NO_VIDEO,
      },
      {
        target: 'tab-more',
        click: true,
        title: 'More to watch, and safe to skip',
        body:
          'More to watch has good parts that did not fit your time. Safe to skip lists what was left out and why, ' +
          'so you can trust what you skip. How it was scored shows the numbers behind the picks.',
        missing: NO_VIDEO,
      },
    ],
  },
  {
    id: 'courses',
    title: 'The Courses page',
    blurb: 'Your courses and curricula, planning a curriculum, and making courses of your own.',
    steps: [
      {
        at: '/courses',
        target: 'courses',
        title: 'Your courses',
        body:
          'Paste a YouTube playlist on the first page and it becomes a course: Curio queues its lectures and ' +
          'builds one playlist from the best parts of all of them. Curricula are listed here too.',
      },
      {
        target: 'plan',
        click: true,
        title: 'Plan a curriculum',
        body:
          'Say what you want to learn. Suggest ticks what in your library helps, with a reason; Find on YouTube ' +
          'looks for courses you do not have yet. Make the curriculum orders them from the basics up. Name the ' +
          'ideas you want in the goal: the playlist is chosen for them. For a topic your library does not cover, ' +
          'Learn something new on the first page searches YouTube alone.',
      },
      {
        target: 'group',
        click: true,
        title: 'A course from your own videos',
        body: 'Tick videos you have analyzed to make them one course, with one playlist across them.',
        missing: 'Once you have two analyzed videos, you can group them into a course of your own here.',
      },
      {
        target: 'combine',
        click: true,
        title: 'A learning path',
        body:
          'Tick courses in the order to take them: they become one path, with one playlist that leaves out what ' +
          'a later course teaches again.',
        missing: 'With two courses or more, you can combine them into a learning path here.',
      },
    ],
  },
  {
    id: 'course',
    title: 'A course’s page',
    blurb: 'One playlist across every lecture, and what to do with it.',
    steps: [
      {
        at: COURSE,
        target: 'course-plan',
        title: 'One playlist for the whole course',
        body:
          'The best parts of every lecture, for the time you choose, leaving out what one lecture teaches again. ' +
          'Change the length and build it again any time. Parts marked Key to your goal are the ones the rest ' +
          'builds on.',
        missing: NO_COURSE,
      },
      {
        target: 'course-playlist',
        title: 'The course playlist',
        body:
          'Every part with its lecture, in the order to watch it. Play one and the rest follow; pin a moment and ' +
          'edit the playlist as on a video.',
        missing: NO_COURSE,
      },
      {
        target: 'course-tab-miss',
        click: true,
        title: 'Easy to miss',
        body: 'The points of the course that matter most for your goal, each linked to where it is taught.',
        missing: 'This course has no checklist yet: it is written when the playlist is built.',
      },
      {
        target: 'course-tab-ask',
        click: true,
        title: 'Ask the course',
        body: 'A question answered from every lecture at once, with links to each moment.',
        missing: NO_COURSE,
      },
      {
        target: 'course-tab-lectures',
        click: true,
        title: 'The lectures',
        body:
          'Every lecture with its state, its own page, and what is still queued. Quiz and flashcards and Repeats ' +
          '(what was left out because another lecture teaches it) are in the tabs beside it.',
        missing: NO_COURSE,
      },
    ],
  },
  {
    id: 'curriculum',
    title: 'A curriculum',
    blurb: 'One goal across many courses and videos: its goal, its order, and why.',
    steps: [
      {
        at: CURRICULUM,
        target: 'curriculum',
        title: 'A curriculum',
        body:
          'One goal across courses and single videos. Everything a course has works here too; its playlist is ' +
          'picked for the goal, and leaves out what you have already watched anywhere.',
        missing: NO_CURRICULUM,
      },
      {
        target: 'curriculum-goal',
        click: true,
        title: 'Change the goal',
        body:
          'The playlist follows the ideas the goal names. Suggest a fuller goal names them from what the lectures ' +
          'teach; a new goal is rated again on the next build.',
        missing: NO_CURRICULUM,
      },
      {
        target: 'curriculum-order',
        title: 'Whole lectures, or section by section',
        body:
          'Whole lectures plays each one through, from introductory to advanced. Section by section takes each ' +
          'idea where it is taught best, with what it needs first. Order them again starts the order from scratch.',
        missing: NO_CURRICULUM,
      },
    ],
  },
  {
    id: 'queue',
    title: 'The overnight queue',
    blurb: 'Why videos wait for the night, and how to start one now.',
    steps: [
      {
        at: '/queue',
        target: 'queue',
        title: 'The overnight queue',
        body:
          'A local model takes minutes a video, so what you queue is analyzed at night while the computer is free, ' +
          'one at a time, with its notes and quiz. Lectures of new courses and curricula wait here too.',
      },
      {
        target: 'queue-list',
        title: 'Start now, remove, or change the goal',
        body:
          'Analyze a waiting video now instead of tonight, remove it, or give every waiting video your current goal.',
        missing: 'Nothing is waiting right now. When something is, you can start it now from here.',
      },
    ],
  },
  {
    id: 'gpu',
    title: 'The GPU page',
    blurb: 'Who is using the GPU right now.',
    steps: [
      {
        at: '/gpu',
        target: 'gpu',
        title: 'Who is using the GPU',
        body:
          'If Curio feels slow, look here: the programs on the GPU, the models Ollama has loaded, and what Curio ' +
          'itself is doing. The queue waits while another program uses the GPU.',
      },
    ],
  },
  {
    id: 'review',
    title: 'Review flashcards',
    blurb: 'Spaced review of the cards from every video.',
    steps: [
      {
        at: '/review',
        target: 'review',
        title: 'Flashcards, a few minutes a day',
        body:
          'Cards due today from every video. Say honestly whether you remembered each: Curio brings back the ones ' +
          'you forgot in a few minutes and spaces out the ones you know. The menu shows how many are due.',
      },
    ],
  },
  {
    id: 'phone',
    title: 'On your phone',
    blurb: 'Using Curio from your phone or another computer.',
    steps: [
      {
        title: 'Curio on your phone',
        body:
          'Open the same address on your phone, on the same home network. Everything is shared between ' +
          'devices: your goal, videos, courses, playlists and flashcards. A tour you have taken is remembered on ' +
          'each device separately.',
      },
      {
        title: 'There is no login',
        body:
          'Anyone who can reach Curio on your network can use it and see everything in it. Use it only on ' +
          'networks you trust, and never open it to the internet.',
      },
    ],
  },
]

export const tourById = (id: string) => TOURS.find((t) => t.id === id)

// The running tour, kept for the tab (so a reload keeps it) and shared with every component.
export interface TourState {
  id: string
  step: number
  /** Tours still to take after this one (the whole site, in one go). */
  next: string[]
}

const RUNNING = 'curio.tour.running'
const DONE = 'curio.tours.done'
const OFFERED = 'curio.tour.offered'

function read<T>(store: Storage, key: string, fallback: T): T {
  try {
    const raw = store.getItem(key)
    return raw ? (JSON.parse(raw) as T) : fallback
  } catch {
    return fallback
  }
}

let state: TourState | null = read<TourState | null>(sessionStorage, RUNNING, null)
let done: string[] = read<string[]>(localStorage, DONE, [])
const listeners = new Set<() => void>()

function emit() {
  for (const l of listeners) l()
}

function subscribe(l: () => void) {
  listeners.add(l)
  return () => listeners.delete(l)
}

function set(next: TourState | null) {
  state = next
  if (next) sessionStorage.setItem(RUNNING, JSON.stringify(next))
  else sessionStorage.removeItem(RUNNING)
  emit()
}

export function startTour(id: string, next: string[] = []) {
  if (tourById(id)) set({ id, step: 0, next })
  markOffered()
}

/** Every tour, one after another. */
export const startAllTours = () => startTour(TOURS[0].id, TOURS.slice(1).map((t) => t.id))

export function goToStep(step: number) {
  if (state) set({ ...state, step })
}

/** Ends the tour; a tour taken to its last step counts as taken, and the next one in
 *  the chain starts. */
export function endTour(finished: boolean) {
  if (state && finished && !done.includes(state.id)) {
    done = [...done, state.id]
    localStorage.setItem(DONE, JSON.stringify(done))
  }
  if (state && finished && state.next.length) set({ id: state.next[0], step: 0, next: state.next.slice(1) })
  else set(null)
}

/** Leaves this tour without taking it (it has nothing to show yet) for the next one. */
export function skipTour() {
  if (state?.next.length) set({ id: state.next[0], step: 0, next: state.next.slice(1) })
  else set(null)
}

export function markOffered() {
  localStorage.setItem(OFFERED, '1')
  emit()
}

export const useTourState = () => useSyncExternalStore(subscribe, () => state)
export const useToursDone = () => useSyncExternalStore(subscribe, () => done)
/** Whether a first visit has been offered the getting-started tour (taken or declined). */
export const useOffered = () => useSyncExternalStore(subscribe, () => localStorage.getItem(OFFERED) === '1')
