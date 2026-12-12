#!/usr/bin/env bash
# Build, start, stop and run Curio in Podman.
#
#   ./curio.sh build              build the image (web app + API)
#   ./curio.sh start              start in the background, then wait until it's healthy
#   ./curio.sh stop               stop and remove the container (data is kept)
#   ./curio.sh restart            stop, then start
#   ./curio.sh run                run in the foreground (Ctrl+C stops it)
#   ./curio.sh status             show whether it's running and healthy
#   ./curio.sh logs [-f]          show (or follow) the server log
#   ./curio.sh analyze <url> ...  analyze a video with the CLI inside the image
#   ./curio.sh queue [<url> ...]  queue a video for the overnight queue, or list the queue
#   ./curio.sh shell              open a shell in the running container
#   ./curio.sh health             print the running server's health (JSON)
#   ./curio.sh backup [file]      copy the database out of the volume (default:
#                                 curio-backup-<date>.db); safe while Curio runs
#   ./curio.sh restore <file>     replace the database with a backup (Curio must be stopped;
#                                 the old one is kept in the volume as curio.db.before-restore)
#   ./curio.sh deploy [host] [--force]
#                                 build here, then install and restart Curio on another
#                                 machine over SSH (default host: CURIO_DEPLOY_HOST). It waits
#                                 for nothing: if Curio there is busy it's left running on the
#                                 old version unless --force; restart it later
#
# Settings (environment variables, or lines like CURIO_PORT=8471 in ./curio.local, which
# holds this machine's own settings and isn't part of the code):
#   CURIO_PORT          host port for the app                       (default 8470)
#   CURIO_BIND          host address to publish on                  (default 0.0.0.0: every
#                       device on your network can open it; 127.0.0.1 keeps it to this machine)
#   CURIO_IMAGE         image name                                  (default localhost/curio:latest)
#   CURIO_CONTAINER     container name                              (default curio)
#   CURIO_VOLUME        named volume holding the SQLite database    (default curio-data)
#   CURIO_OLLAMA_URL    Ollama as seen from the container
#                       (default http://host.containers.internal:11434)
#   CURIO_GPU_CHECK     1 = let the container read GPU utilization (nvidia-smi through
#                       CDI), so the overnight queue waits while the GPU is in use;
#                       0 = don't (the queue then checks only Ollama). Default: 1 when
#                       an NVIDIA CDI spec exists (nvidia-ctk cdi generate).
#   CURIO_GPU_PROCESSES 1 = with the GPU check, also share the host's process list
#                       (--pid=host) so the GPU page can name the programs using the
#                       GPU and Ollama's clients; 0 = don't (the page then shows only
#                       the card and Ollama's models).
#                       Default: 1.
#   CURIO_RESTART       Podman restart policy: always = start again after a reboot
#                       (needs podman-restart.service for the user)  (default no)
#   CURIO_DEPLOY_HOST   SSH host for ./curio.sh deploy                (no default)
#   CURIO_DEPLOY_DIR    where deploy puts Curio on that host, relative to its home
#                       (default curio)
# Values in ./.env (API keys, models, weights) are passed to the container.
set -euo pipefail

cd "$(dirname "$0")"

# This machine's own settings; variables already set in the environment win.
if [[ -f curio.local ]]; then
  while IFS='=' read -r key value; do
    [[ "$key" =~ ^[A-Z_][A-Z0-9_]*$ ]] || continue
    [[ -n "${!key+x}" ]] || export "$key=$value"
  done < curio.local
fi

PORT="${CURIO_PORT:-8470}"
BIND="${CURIO_BIND:-0.0.0.0}"
# Where this machine reaches the app (0.0.0.0 is a bind address, not one to connect to).
LOCAL="$([[ "$BIND" == "0.0.0.0" ]] && echo 127.0.0.1 || echo "$BIND")"
IMAGE="${CURIO_IMAGE:-localhost/curio:latest}"
NAME="${CURIO_CONTAINER:-curio}"
VOLUME="${CURIO_VOLUME:-curio-data}"
OLLAMA_URL="${CURIO_OLLAMA_URL:-http://host.containers.internal:11434}"
RESTART="${CURIO_RESTART:-no}"

# Rootless Podman's pasta network resolves host.containers.internal to the host's LAN
# address, which pasta treats as the container's own, so Ollama on the host is
# unreachable. Map a fixed address to the host instead and point the name at it.
HOST_ALIAS_IP="169.254.1.2"
NET_ARGS=(--network "pasta:--map-guest-addr,${HOST_ALIAS_IP}" --add-host "host.containers.internal:${HOST_ALIAS_IP}")

die() { echo "curio.sh: $*" >&2; exit 1; }

command -v podman >/dev/null || die "podman is not installed."

env_args() {
  local args=()
  [[ -f .env ]] && args+=(--env-file .env)
  # These must point inside the container, whatever .env says for local runs.
  args+=(-e "CURIO_OLLAMA_HOST=${OLLAMA_URL}" -e "CURIO_DATABASE_URL=sqlite:////app/data/curio.db")
  printf '%s\n' "${args[@]}"
}

image_exists() { podman image exists "$IMAGE"; }

ensure_port_free() {
  if (exec 3<>"/dev/tcp/${LOCAL}/${PORT}") 2>/dev/null; then
    die "port ${PORT} is already in use on ${BIND} by another program. Choose another: CURIO_PORT=8471 ./curio.sh $1"
  fi
}
# The addresses to open Curio at, one per line: this machine, then the LAN.
urls() {
  echo "http://${LOCAL}:${PORT}"
  if [[ "$BIND" == "0.0.0.0" ]]; then
    local ip
    for ip in $(hostname -I 2>/dev/null); do
      # IPv4 LAN addresses only; skip container and VPN bridges.
      [[ "$ip" =~ ^(10|172\.(1[6-9]|2[0-9]|3[01])|192\.168)\. ]] && [[ ! "$ip" =~ ^10\.88\. ]] && echo "http://${ip}:${PORT}"
    done
  fi
}

print_urls() {
  local first=1 u
  while read -r u; do
    if ((first)); then echo "Curio is running at $u"; first=0; else echo "  on your network: $u"; fi
  done < <(urls)
}

running() { [[ "$(podman container inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null)" == "true" ]]; }

build() {
  echo "Building $IMAGE…"
  # Docker format keeps the HEALTHCHECK (the OCI format drops it).
  podman build --format docker -t "$IMAGE" -f Containerfile .
}

ensure_image() { image_exists || build; }

check_ollama() {
  # Only a warning: with ANTHROPIC_API_KEY set, Ollama isn't needed.
  # Ollama as this machine reaches it (it may be on another machine).
  local url="${OLLAMA_URL/host.containers.internal/127.0.0.1}"
  if ! curl -sf --max-time 2 "${url}/api/version" >/dev/null 2>&1; then
    echo "Warning: Ollama isn't answering at ${url}. Analyses will fail" >&2
    echo "unless ANTHROPIC_API_KEY is set in .env. Start it with: ollama serve" >&2
  fi
}

check_container_ollama() {
  if ! podman exec "$NAME" python -c "import urllib.request; urllib.request.urlopen('${OLLAMA_URL}/api/version', timeout=3)" >/dev/null 2>&1; then
    echo "Warning: the container can't reach Ollama at ${OLLAMA_URL}. Analyses with Ollama will" >&2
    echo "fail. Make sure Ollama listens on all interfaces (OLLAMA_HOST=0.0.0.0), or set CURIO_OLLAMA_URL." >&2
  fi
}

# The container reads utilization only; Ollama on the host does the GPU work.
gpu_args() {
  local want="${CURIO_GPU_CHECK:-}"
  if [[ -z "$want" ]]; then
    want=0
    [[ -f /etc/cdi/nvidia.yaml || -f /var/run/cdi/nvidia.yaml ]] && want=1
  fi
  [[ "$want" == 1 ]] || return 0
  printf '%s\n' --device nvidia.com/gpu=all
  # The GPU page names the programs on the GPU: it needs the host's /proc.
  [[ "${CURIO_GPU_PROCESSES:-1}" == 1 ]] && printf '%s\n' --pid=host
  return 0
}

container_args() {
  local -a envs gpu
  mapfile -t envs < <(env_args)
  mapfile -t gpu < <(gpu_args)
  # The host's clock zone, so the queue hours are local time.
  local -a tz=()
  [[ -e /etc/localtime ]] && tz=(-v /etc/localtime:/etc/localtime:ro)
  printf '%s\n' --name "$NAME" --restart "$RESTART" -p "${BIND}:${PORT}:8000" -v "${VOLUME}:/app/data" "${NET_ARGS[@]}" "${envs[@]}" \
    "${gpu[@]}" "${tz[@]}"
}

start() {
  ensure_image
  if running; then
    echo "Curio is already running."
    print_urls
    return
  fi
  podman rm -f "$NAME" >/dev/null 2>&1 || true
  ensure_port_free start
  check_ollama
  local -a args
  mapfile -t args < <(container_args)
  podman run -d --replace "${args[@]}" "$IMAGE" >/dev/null
  echo -n "Starting Curio"
  for _ in $(seq 60); do
    if curl -sf --max-time 2 "http://${LOCAL}:${PORT}/api/v1/health" >/dev/null 2>&1; then
      echo
      print_urls
      check_container_ollama
      return
    fi
    running || { echo; podman logs --tail 30 "$NAME" >&2; die "the container exited during startup."; }
    echo -n "."
    sleep 1
  done
  echo
  die "Curio didn't become healthy within 60 s. See: ./curio.sh logs"
}

stop() {
  if podman container exists "$NAME"; then
    # A running analysis is marked as interrupted the next time Curio starts.
    podman stop -t 10 "$NAME" >/dev/null && podman rm "$NAME" >/dev/null
    echo "Curio stopped. Your analyses are kept in the '$VOLUME' volume."
  else
    echo "Curio isn't running."
  fi
}

run_foreground() {
  ensure_image
  podman rm -f "$NAME" >/dev/null 2>&1 || true
  ensure_port_free run
  check_ollama
  local -a args
  mapfile -t args < <(container_args)
  urls | sed '1s/^/Curio will be at /; 2,$s/^/  on your network: /'
  echo "(Ctrl+C to stop)"
  exec podman run --rm -it "${args[@]}" "$IMAGE"
}

status() {
  if running; then
    local health
    health="$(curl -sf --max-time 2 "http://${LOCAL}:${PORT}/api/v1/health" 2>/dev/null || true)"
    print_urls
    [[ -n "$health" ]] && echo "Health: $health" || echo "Health check isn't answering yet."
  else
    echo "Curio isn't running."
    return 1
  fi
}

analyze() {
  [[ $# -ge 1 ]] || die "usage: ./curio.sh analyze <youtube url> [--profile technical] [--minutes 20] …"
  ensure_image
  local -a envs
  mapfile -t envs < <(env_args)
  podman run --rm -v "${VOLUME}:/app/data" "${NET_ARGS[@]}" "${envs[@]}" "$IMAGE" curio analyze "$@"
}

# The database, read with SQLite's backup API, so a running Curio can keep writing.
backup() {
  local out="${1:-curio-backup-$(date +%F-%H%M).db}"
  ensure_image
  [[ -e "$out" ]] && die "$out already exists."
  local snap="/tmp/curio-backup.db"
  local py="import sqlite3; d=sqlite3.connect('${snap}'); sqlite3.connect('/app/data/curio.db').backup(d); d.close()"
  if running; then
    podman exec "$NAME" python -c "$py"
    podman cp "$NAME:$snap" "$out"
    podman exec "$NAME" rm -f "$snap"
  else
    podman volume exists "$VOLUME" || die "there's no '$VOLUME' volume to back up."
    podman run --rm -v "${VOLUME}:/app/data" "$IMAGE" sh -c "test -f /app/data/curio.db && python -c \"$py\" && cat $snap && rm -f $snap" >"$out" \
      || { rm -f "$out"; die "couldn't read the database in '$VOLUME'."; }
  fi
  echo "Backed up to $out ($(du -h "$out" | cut -f1))."
}

restore() {
  local file="${1:-}"
  [[ -f "$file" ]] || die "usage: ./curio.sh restore <backup.db>"
  running && die "stop Curio first: ./curio.sh stop"
  ensure_image
  podman volume exists "$VOLUME" || podman volume create "$VOLUME" >/dev/null
  podman run --rm -i -v "${VOLUME}:/app/data" "$IMAGE" sh -c '
    set -e
    cat >/app/data/.restore.db
    python -c "import sqlite3,sys; r=sqlite3.connect(\"/app/data/.restore.db\").execute(\"pragma integrity_check\").fetchone()[0]; sys.exit(r != \"ok\")"
    if [ -f /app/data/curio.db ]; then mv /app/data/curio.db /app/data/curio.db.before-restore; fi
    rm -f /app/data/curio.db-wal /app/data/curio.db-shm
    mv /app/data/.restore.db /app/data/curio.db' <"$file" || die "the backup couldn't be restored (is it a Curio database?)."
  echo "Restored $file into the '$VOLUME' volume. Start Curio: ./curio.sh start"
}

# Build here, send the image and this folder to another machine, and restart Curio there.
# That machine keeps its own .env (copied from here only if it has none) and curio.local.
deploy() {
  local host="" force=0 arg
  for arg in "$@"; do
    case "$arg" in
      --force) force=1 ;;
      -*) die "unknown option $arg" ;;
      *) host="$arg" ;;
    esac
  done
  host="${host:-${CURIO_DEPLOY_HOST:-}}"
  [[ -n "$host" ]] || die "usage: ./curio.sh deploy <ssh host> (or set CURIO_DEPLOY_HOST in curio.local)"
  local dir="${CURIO_DEPLOY_DIR:-curio}" qdir
  qdir="$(printf '%q' "$dir")"
  command -v rsync >/dev/null || die "rsync is not installed."
  ssh -o BatchMode=yes "$host" "command -v podman >/dev/null && command -v rsync >/dev/null" \
    || die "can't reach $host over SSH, or it lacks podman or rsync."

  build
  echo "Copying Curio to $host:$dir…"
  ssh "$host" "mkdir -p $qdir"
  git ls-files -z --cached --others --exclude-standard \
    | rsync -a --from0 --files-from=- ./ "$host:$dir/"
  if [[ -f .env ]] && ! ssh "$host" "test -f $qdir/.env"; then
    rsync -a .env "$host:$dir/.env"
  fi
  echo "Sending the image to $host…"
  podman save --format docker-archive "$IMAGE" | ssh -C "$host" podman load -q

  # Don't cut off an analysis: Curio there reports whether it's working on something.
  local busy
  busy="$(ssh "$host" "cd $qdir && ./curio.sh health" 2>/dev/null || true)"
  if [[ "$busy" == *'"busy":true'* && "$force" == 0 ]]; then
    echo "Curio on $host is working on something, so it's still running the old version."
    echo "Restart it when it's idle: ssh $host 'cd $dir && ./curio.sh restart'  (or deploy --force)"
    return
  fi
  ssh "$host" "cd $qdir && ./curio.sh restart"
}

case "${1:-}" in
  build) build ;;
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  run) run_foreground ;;
  status) status ;;
  logs) shift; podman logs "$@" "$NAME" ;;
  analyze) shift; analyze "$@" ;;
  queue) shift; running || die "Curio isn't running. Start it first: ./curio.sh start"; podman exec "$NAME" curio queue "$@" ;;
  shell) running || die "Curio isn't running."; podman exec -it "$NAME" bash ;;
  health) running && curl -sf --max-time 3 "http://${LOCAL}:${PORT}/api/v1/health" ;;
  backup) shift; backup "$@" ;;
  restore) shift; restore "$@" ;;
  deploy) shift; deploy "$@" ;;
  *)
    sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
    [[ -z "${1:-}" ]] || exit 1
    ;;
esac
