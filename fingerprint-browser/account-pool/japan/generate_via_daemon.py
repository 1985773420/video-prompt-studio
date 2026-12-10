#!/usr/bin/env python3
"""Generate a video via a resident slot daemon (Phase 4).

Replaces dispatch_test.py (send) + download_anchor.py (retrieve), which
opened their own Camoufox browser on the account profile and would now
collide with the resident daemon's profile lock. This script opens NO
browser: every page operation goes through the slot daemon's Unix socket
(daemon_client protocol), and the daemon's main page does the work.

Flow (Phase 5A scheduler):
  0. if the slot daemon is down, wake it via daemon_manager.py wake
     (memory-gated: MemAvailable >= 600MB and active < MAX_ACTIVE;
     LRU eviction of a warm-idle on-demand daemon first). A memory /
     at-cap refusal means QUEUE and retry every 30s for up to
     --queue-timeout-mins (default 10); on timeout the queue item
     stays QUEUED (exit 4), it is NOT marked failed.
  1. flock run/daemon-jp-N.generate.lock -- queue-wait, not fail-fast:
     if the slot is busy, wait and retry every --queue-poll-secs
     (default 30s) for up to --queue-timeout-mins (default 10 min);
     on timeout exit 4 with stage queue-timeout (item stays queued).
  2. check_session            -> abort unless logged in
  3. goto muse.ai chat home   -> snapshot pre-existing video srcs
  4. send_prompt {text}       -> daemon fills the chat input + Enter
  5. poll evaluate every 15s (default, up to --timeout-mins) for the
     reply video to THIS prompt: the first 720x1280 / h-full non-avatar
     video AFTER this prompt's message in document order (anchor = a
     slice from the middle of the prompt, which no older message
     shares). Snapshot-by-blob-src is NOT used as the acceptance test:
     the chat list is virtualized and old videos re-mount with FRESH
     blob URLs after a prompt is sent, so "new src" false-fires on an
     old clip (measured live 2026-12-09: the same old clip changed blob
     f5a20d6c -> c0ea309d, and the first Phase 4 run downloaded an
     11.05s golden-retriever clip instead of the 3s cat clip). When
     --expected-secs is given, a candidate whose loaded duration
     mismatches by >1.5s is also rejected and polling continues.
  6. download_video {out_path, src} -> in-page <a download> via
     page.expect_download inside the daemon
  7. ffprobe verify: 720x1280, 23-25fps, duration vs --expected-secs
     (if given), audio stream present

--no-send resumes an interrupted run: it skips step 4 (the prompt was
already sent in the earlier run) and goes straight to polling for the
reply video with the same anchor. It NEVER sends a second prompt, so a
resume costs no extra generation quota. Use it after a run that died
between send and download, or to re-validate the poll logic.

Progress is printed as one JSON object per line on stdout (stage,
elapsed_secs, detail) so a space task can stream it back live. The
prompt text is read from --prompt-file into memory only and is NEVER
printed or logged; the final JSON contains no prompt text either.

Usage:
  generate_via_daemon.py <slot> --prompt-file <file> --out <out.mp4>
      [--timeout-mins 10] [--poll-secs 15] [--expected-secs 3]
  generate_via_daemon.py <slot> --prompt-file <file> --out <out.mp4>
      --no-send [--timeout-mins 5] [--expected-secs 3]   # resume only

Exit: 0 on verified success, 2 on failure (final JSON on stdout
explains the stage), 3 if another generation already holds the slot lock
(legacy; the queue-wait below normally prevents this), 4 on
queue-timeout -- the queue item stays QUEUED and must be retried later,
it is NOT a failure.
"""
import argparse, fcntl, json, os, socket, subprocess, sys, time

_STUDIO_HOME = os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio"))
JAPAN = os.path.join(_STUDIO_HOME, "fingerprint-browser/account-pool/japan")
RUN_DIR = os.path.join(JAPAN, "run")
SOCKET_TIMEOUT = 200  # daemon CMD_TIMEOUT_SECS (180) + margin

sys.path.insert(0, JAPAN)
from daemon import FIND_NEW_VIDEO_JS  # single source of truth for the poll

SNAPSHOT_JS = """() => {
  return [...document.querySelectorAll('video')].map(
    v => (v.currentSrc || v.src || ''));
}"""


def distinct_slice(text):
    """Same algorithm as daemon.Daemon._distinct_slice: middle 40 chars
    of the prompt (or the whole prompt if short). Keep in sync."""
    t = text.strip()
    if len(t) <= 40:
        return t
    mid = len(t) // 2
    return t[max(0, mid - 20):mid + 20]


def call_daemon(slot, cmd, args=None, timeout=SOCKET_TIMEOUT):
    """One JSON command to the slot daemon; returns the result dict.

    Raises RuntimeError on socket failure or ok=false. The prompt text
    travels inside `args` but is never printed here.
    """
    sock_path = os.path.join(RUN_DIR, f"daemon-jp-{slot}.sock")
    req = {"id": f"gen-{os.getpid()}-{int(time.time())}", "cmd": cmd,
           "args": args or {}}
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(sock_path)
        s.sendall((json.dumps(req) + "\n").encode("utf-8"))
        buf = b""
        while b"\n" not in buf:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
            if len(buf) > 2_000_000:
                raise RuntimeError("daemon response too large")
        resp = json.loads(buf.split(b"\n", 1)[0].decode("utf-8"))
    except Exception as e:
        raise RuntimeError(f"daemon call {cmd} failed: {e}")
    finally:
        try:
            s.close()
        except Exception:
            pass
    if not resp.get("ok"):
        raise RuntimeError(f"daemon {cmd} failed: {resp.get('error')}")
    return resp.get("result") or {}


def ffprobe_verify(path, expected_secs):
    """ffprobe the file; return (ok, detail dict)."""
    r = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json",
                        "-show_streams", "-show_format", path],
                       capture_output=True, text=True, timeout=60)
    info = json.loads(r.stdout) if r.stdout.strip() else {}
    streams = info.get("streams", [])
    vs = next((s for s in streams if s.get("codec_type") == "video"), {})
    astream = next((s for s in streams if s.get("codec_type") == "audio"),
                   None)
    w, h = vs.get("width"), vs.get("height")
    fps_s = vs.get("r_frame_rate") or vs.get("avg_frame_rate") or "0/1"
    try:
        num, den = fps_s.split("/")
        fps = float(num) / float(den) if float(den) else 0.0
    except Exception:
        fps = 0.0
    dur = float(info.get("format", {}).get("duration") or 0)
    detail = {"width": w, "height": h, "fps": round(fps, 2),
              "duration": round(dur, 2), "audio": astream is not None,
              "size_bytes": os.path.getsize(path)}
    checks = {"resolution_720x1280": (w == 720 and h == 1280),
              "fps_23_25": (23 <= fps <= 25),
              "has_audio": astream is not None}
    if expected_secs is not None:
        checks["duration_matches"] = abs(dur - expected_secs) <= 1.5
    else:
        checks["duration_positive"] = dur >= 1.0
    detail["checks"] = checks
    return all(checks.values()), detail


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slot", type=int)
    ap.add_argument("--prompt-file", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout-mins", type=float, default=10)
    ap.add_argument("--poll-secs", type=float, default=15)
    ap.add_argument("--expected-secs", type=float, default=None)
    ap.add_argument("--no-send", action="store_true",
                    help="resume: prompt already sent in an earlier run; "
                         "skip send_prompt and poll for its reply video")
    ap.add_argument("--attach-image", default=None,
                    help="local image file to attach to the composer before "
                         "sending (splice anchor: previous shot's last "
                         "frame); skipped in --no-send mode")
    ap.add_argument("--queue-timeout-mins", type=float, default=10,
                    help="Phase 5A: how long to wait in the queue (slot "
                         "busy or wake refused for memory) before giving "
                         "up with exit 4 (item stays QUEUED, not failed)")
    ap.add_argument("--queue-poll-secs", type=float, default=30,
                    help="Phase 5A: retry interval while queued")
    a = ap.parse_args()

    t0 = time.time()
    out_path = os.path.abspath(a.out)

    def progress(stage, **kw):
        d = {"stage": stage, "elapsed_secs": round(time.time() - t0, 1)}
        d.update(kw)
        print(json.dumps(d, ensure_ascii=False), flush=True)

    def fail(stage, error, **kw):
        d = {"ok": False, "slot": a.slot, "stage": stage, "error": str(error),
             "elapsed_secs": round(time.time() - t0, 1)}
        d.update(kw)
        print(json.dumps(d, ensure_ascii=False), flush=True)
        return 2

    # --- slot generation lock (Phase 5A: QUEUE-WAIT, not fail-fast) ---
    # If the slot is busy, wait and retry every --queue-poll-secs for up
    # to --queue-timeout-mins. On timeout the queue item stays QUEUED
    # (exit 4) -- it is NOT a failure and must be retried later.
    os.makedirs(RUN_DIR, exist_ok=True)
    lock_path = os.path.join(RUN_DIR, f"daemon-jp-{a.slot}.generate.lock")
    lock_f = open(lock_path, "w")
    queue_deadline = time.time() + a.queue_timeout_mins * 60
    while True:
        try:
            fcntl.flock(lock_f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.time() >= queue_deadline:
                d = {"ok": False, "slot": a.slot, "stage": "queue-timeout",
                     "error": f"slot {a.slot} stayed busy for "
                              f"{a.queue_timeout_mins} min; queue item stays "
                              f"QUEUED (not failed) -- retry later",
                     "elapsed_secs": round(time.time() - t0, 1)}
                print(json.dumps(d, ensure_ascii=False), flush=True)
                return 4
            progress("queued", reason=f"slot {a.slot} busy; waiting in queue",
                     waited_secs=round(time.time() - t0, 1),
                     queue_timeout_mins=a.queue_timeout_mins)
            time.sleep(a.queue_poll_secs)
    lock_f.write(f"pid={os.getpid()} started={time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    lock_f.flush()
    # Daemon-side generation owner (Phase 4 fix): every page-mutating
    # call carries this owner so the daemon can serialize generations
    # across ALL socket callers, not just flock holders. The matching
    # download_video releases the hold; the finally block below releases
    # it on any failure path so a dead run never blocks the slot.
    OWNER = f"gen-{a.slot}-{os.getpid()}"

    def release_gen_hold():
        try:
            call_daemon(a.slot, "release_generation", {"owner": OWNER},
                        timeout=30)
        except Exception:
            pass

    try:
        if a.no_send:
            # Resume takes over the slot from a crashed earlier run:
            # its holder (a different pid) can no longer release the
            # hold itself. The flock above already guarantees no other
            # generate_via_daemon.py is running on this slot.
            try:
                took = call_daemon(a.slot, "release_generation",
                                   {"owner": OWNER, "force": True},
                                   timeout=30)
                progress("gen-lock-takeover", released=took.get("released"),
                         detail=took.get("detail"))
            except Exception as e:
                progress("gen-lock-takeover-failed", error=str(e)[:200])
        with open(a.prompt_file, encoding="utf-8") as f:
            prompt = f.read()
        if not prompt.strip():
            return fail("prompt", "prompt file is empty")
        progress("prompt-loaded", prompt_chars=len(prompt))

        # 0. slot daemon reachable? A cold on-demand slot is woken here
        # under the scheduler rules (daemon_manager.py wake: memory-gated
        # >=600MB, active < MAX_ACTIVE, LRU eviction first). A memory /
        # at-cap refusal means QUEUE and retry, not failure; any other
        # wake failure (proxy not listening / daemon not responding)
        # fails the run and the slot goes to 15-min backoff (space-side).
        def daemon_reachable():
            try:
                call_daemon(a.slot, "status", {}, timeout=30)
                return True
            except Exception:
                return False

        if not daemon_reachable():
            wake_deadline = time.time() + a.queue_timeout_mins * 60
            woke = False
            while time.time() < wake_deadline:
                r = subprocess.run(
                    [sys.executable, os.path.join(JAPAN, "daemon_manager.py"),
                     "wake", str(a.slot), "--idle-timeout-mins", "30"],
                    capture_output=True, text=True, timeout=180)
                if r.returncode == 0 and daemon_reachable():
                    woke = True
                    break
                out = ((r.stdout or "") + " " + (r.stderr or "")).strip()
                out = " ".join(out.split())[:300]
                if ("memory" in out or "at-cap" in out
                        or "REFUSED" in out):
                    progress("queued",
                             reason="wake refused (memory/at-cap); "
                                    "waiting for a slot to free",
                             detail=out[:200],
                             waited_secs=round(time.time() - t0, 1),
                             queue_timeout_mins=a.queue_timeout_mins)
                    time.sleep(a.queue_poll_secs)
                    continue
                return fail("wake", f"daemon wake failed: {out}")
            if not woke:
                d = {"ok": False, "slot": a.slot, "stage": "queue-timeout",
                     "error": f"slot {a.slot} could not be woken within "
                              f"{a.queue_timeout_mins} min (memory/at-cap); "
                              f"queue item stays QUEUED (not failed)",
                     "elapsed_secs": round(time.time() - t0, 1)}
                print(json.dumps(d, ensure_ascii=False), flush=True)
                return 4
            progress("slot-woken", slot=a.slot)

        # 1. session check
        try:
            sess = call_daemon(a.slot, "check_session", {})
        except Exception as e:
            return fail("check_session", e)
        if not sess.get("logged_in"):
            return fail("check_session",
                        "account not logged in; re-login via daemon "
                        "send_code/enter_code first", session=sess)
        progress("session-ok", hatch_sess=sess.get("hatch_sess"))

        # 2. back to chat home + snapshot pre-existing videos (diagnostic
        # only; the anchor poll below is the acceptance test)
        try:
            call_daemon(a.slot, "goto", {"url": "https://muse.ai/",
                                         "owner": OWNER})
            time.sleep(3)
            seen = set(call_daemon(
                a.slot, "evaluate", {"js": SNAPSHOT_JS}).get("value") or [])
        except Exception as e:
            return fail("goto", e)
        progress("chat-ready", pre_existing_videos=len(seen))

        anchor = distinct_slice(prompt)
        t_sent = time.time()
        if a.no_send:
            # Resume: the prompt was already sent (earlier run); the
            # anchor is this prompt's middle slice, which identifies
            # its message in the chat. No second generation is sent.
            progress("resume-no-send",
                     note="prompt already sent; polling for its reply")
        else:
            # 3b. attach the anchor image first (splice anchor), then
            # 3. send the prompt (text travels socket -> daemon page only)
            if a.attach_image:
                img_path = os.path.abspath(a.attach_image)
                att = None
                for att_try in range(2):
                    try:
                        att = call_daemon(a.slot, "attach_image",
                                          {"path": img_path, "owner": OWNER})
                        break
                    except Exception as e:
                        if att_try == 0:
                            time.sleep(5)
                            continue
                        return fail("attach_image", e)
                progress("image-attached", check=att.get("check"))
            try:
                sent = call_daemon(a.slot, "send_prompt",
                                   {"text": prompt, "owner": OWNER})
            except Exception as e:
                release_gen_hold()
                return fail("send_prompt", e)
            t_sent = time.time()
            progress("prompt-sent", confirmed_by=sent.get("confirmed_by"))

        # 4. poll for the reply video: first target video AFTER this
        # prompt's message in document order (anchor-based; blob-src
        # snapshots are unreliable -- old clips re-mount with fresh
        # blob URLs). A candidate whose loaded duration mismatches
        # --expected-secs is rejected and polling continues.
        deadline = t_sent + a.timeout_mins * 60
        target_src = None
        target_info = None
        while time.time() < deadline:
            time.sleep(a.poll_secs)
            try:
                v = call_daemon(a.slot, "evaluate",
                                {"js": FIND_NEW_VIDEO_JS,
                                 "arg": anchor}).get("value") or {}
            except Exception as e:
                progress("poll-error", error=str(e)[:200])
                continue
            cand = v.get("target")
            dur = v.get("dur")
            if cand and a.expected_secs is not None and isinstance(dur, (int, float)) and dur > 0:
                if abs(dur - a.expected_secs) > 1.5:
                    progress("poll-reject",
                             reason="duration-mismatch",
                             candidate_dur=dur,
                             expected_secs=a.expected_secs,
                             videos_on_page=v.get("count"))
                    continue
            if cand:
                target_src, target_info = cand, v
                break
            progress("polling", videos_on_page=v.get("count"),
                     anchor_found=v.get("anchor_found"),
                     after_anchor=v.get("after_count"))
        if not target_src:
            release_gen_hold()
            return fail("wait-video",
                        f"no reply video to this prompt appeared within "
                        f"{a.timeout_mins} min",
                        waited_secs=round(time.time() - t_sent, 1))
        appeared_after = round(time.time() - t_sent, 1)
        progress("video-appeared", appeared_after_secs=appeared_after,
                 candidate_dur=target_info.get("dur"),
                 anchor_found=target_info.get("anchor_found"))

        # 5. download it via the daemon
        try:
            dl = call_daemon(a.slot, "download_video",
                             {"out_path": out_path,
                              "filename": os.path.basename(out_path),
                              "src": target_src, "owner": OWNER})
        except Exception as e:
            release_gen_hold()
            return fail("download_video", e,
                        appeared_after_secs=appeared_after)
        progress("downloaded", size_bytes=dl.get("size_bytes"),
                 path=dl.get("path"))

        # 6. ffprobe verify
        try:
            ok, detail = ffprobe_verify(out_path, a.expected_secs)
        except Exception as e:
            return fail("ffprobe", e)
        if not ok:
            return fail("verify", "ffprobe checks failed", probe=detail)
        result = {"ok": True, "slot": a.slot, "out": out_path,
                  "mode": "resume" if a.no_send else "generate",
                  "prompt_sent_after_secs": round(t_sent - t0, 1),
                  "video_appeared_after_secs": appeared_after,
                  "total_secs": round(time.time() - t0, 1),
                  "probe": detail}
        print(json.dumps(result, ensure_ascii=False), flush=True)
        return 0
    finally:
        # Never leave the daemon-side hold behind on any exit path
        # (success already released it via download_video; this is a
        # no-op then). A leftover hold would block the slot for up to
        # 10 min (stale timeout).
        try:
            release_gen_hold()
        except Exception:
            pass
        try:
            fcntl.flock(lock_f, fcntl.LOCK_UN)
            lock_f.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
