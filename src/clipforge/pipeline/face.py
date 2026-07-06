"""Adaptive face-tracking for vertical reframing.

Two-pass detection strategy:

  Pass 1 — Scene detection at 10fps (fast, no face detection):
    Extracts small frames (480px wide) at 0.1s intervals, computes grayscale
    histogram Bhattacharyya distances to find the exact frame where a cut
    occurs.  Gives ≤0.1s timing precision (≤3 frames at 30fps).

  Pass 2 — Face detection at 2fps (slow, Haar cascade):
    Extracts half-resolution frames at 0.5s intervals and runs the cascade
    to find the active speaker.

  Merge:
    Each 2fps face sample is tagged with the most precise SC time from pass 1
    that fell in its 0.5s detection window.  The snap keyframe is emitted at
    that precise SC time rather than the coarser face-sample time, eliminating
    the 1–3 frame crop lag after a cut.

Adaptive smoothing between cuts:
  • Face delta 15–40 % without SC  → discard as likely false detection
  • Face delta > 40 % without SC   → instant snap (fallback if SC missed it)
  • Small delta                    → EWMA drift (low alpha = static feel)
  • Max 1 smooth keyframe/second   → prevents sliding-window micro-jitter

None-fill respects scene-change boundaries: the new scene's face comes from
frames after the cut, never from the previous speaker.

The variable-length keyframe list is encoded as a piecewise ffmpeg crop-x
expression:
  • Between smooth keyframes → linear interpolation (natural drift)
  • At snap keyframes        → step change (cut with the camera)
"""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

# ── tuneable constants ────────────────────────────────────────────────────────
_SCENE_SAMPLE_INTERVAL_S = 0.1   # 10fps — precision of scene-change timestamps
_FACE_SAMPLE_INTERVAL_S  = 0.5   # 2fps  — face-detection cadence
_SCENE_CHANGE_THR        = 0.12  # Bhattacharyya distance ≥ this → hard cut
_JUMP_THRESHOLD          = 0.40  # face moves > 40 % of video width → mid-scene snap
_OUTLIER_THRESHOLD       = 0.15  # face jump 15–40 % with no SC → bad detection, discard
_EWMA_ALPHA              = 0.3   # smoothing factor (low = very static feel)
_MIN_CROP_DELTA          = 40    # pixels — hold crop unless it would move at least this far
_MIN_SMOOTH_INTERVAL_S   = 1.0   # max 1 smooth keyframe emitted per second
_SCALE_FACTOR_CV         = 1.1
_MIN_NEIGHBOURS_FACE     = 5
_MIN_NEIGHBOURS_EYE      = 4


# ── per-frame helpers ─────────────────────────────────────────────────────────

def _scene_change_score(prev_gray, curr_gray) -> float:
    """Bhattacharyya distance between two grayscale histograms (0 = same, ~1 = cut)."""
    import cv2
    h1 = cv2.calcHist([prev_gray], [0], None, [64], [0, 256])
    h2 = cv2.calcHist([curr_gray], [0], None, [64], [0, 256])
    cv2.normalize(h1, h1)
    cv2.normalize(h2, h2)
    return float(cv2.compareHist(h1, h2, cv2.HISTCMP_BHATTACHARYYA))


def _largest_face_center_x(img_bgr, min_face_px: int) -> int | None:
    """Eye-midpoint X of the largest detected face in a BGR frame, or None."""
    import cv2

    face_cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    eye_cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_eye.xml"
    )

    gray  = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(
        gray,
        scaleFactor=_SCALE_FACTOR_CV,
        minNeighbors=_MIN_NEIGHBOURS_FACE,
        minSize=(min_face_px, min_face_px),
    )
    if len(faces) == 0:
        return None

    # Largest face → most prominent / closest to camera
    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])

    # Refine with eye midpoint — more accurate than bounding-box centre.
    # Matters because the ~600 px source strip is upscaled ×1.8 to 1080 px.
    roi  = gray[y : y + h, x : x + w]
    eyes = eye_cascade.detectMultiScale(
        roi, scaleFactor=_SCALE_FACTOR_CV, minNeighbors=_MIN_NEIGHBOURS_EYE
    )
    if len(eyes) >= 2:
        eyes_sorted = sorted(eyes, key=lambda e: e[0])
        lx = x + eyes_sorted[0][0]  + eyes_sorted[0][2]  // 2
        rx = x + eyes_sorted[-1][0] + eyes_sorted[-1][2] // 2
        return (lx + rx) // 2

    return x + w // 2


# ── pass 1: scene detection ───────────────────────────────────────────────────

def _detect_scene_changes(
    video_path: Path,
    start_s: float,
    end_s: float,
    ffmpeg_binary: str = "ffmpeg",
) -> list[tuple[float, float]]:
    """Fast pass: return (clip_t, score) for every scene change at 10fps precision.

    Uses 480px-wide frames — large enough for reliable histogram distances, small
    enough to extract and decode quickly.  Does not run face detection.
    """
    from clipforge.ffmpeg import run_ffmpeg
    import cv2

    duration   = end_s - start_s
    scene_fps  = 1.0 / _SCENE_SAMPLE_INTERVAL_S   # 10.0
    tiny_width = 480

    with tempfile.TemporaryDirectory(prefix="clipforge_scdet_") as tmp:
        tmp_dir = Path(tmp)
        out_pat = str(tmp_dir / "sc_%06d.jpg")

        try:
            run_ffmpeg(
                [
                    "-y",
                    "-ss", f"{start_s:.3f}",
                    "-i", str(video_path),
                    "-t", f"{duration:.3f}",
                    "-vf", f"fps={scene_fps},scale={tiny_width}:-2",
                    "-q:v", "8",
                    out_pat,
                ],
                ffmpeg_binary=ffmpeg_binary,
            )
        except Exception as exc:
            log.warning("Scene detection pass failed: %s — SC timing will be coarse", exc)
            return []

        frames    = sorted(tmp_dir.glob("sc_*.jpg"))
        detected: list[tuple[float, float]] = []
        prev_gray = None

        for i, fp in enumerate(frames):
            t   = i * _SCENE_SAMPLE_INTERVAL_S
            img = cv2.imread(str(fp))
            if img is None:
                prev_gray = None
                continue
            curr_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            if prev_gray is not None:
                score = _scene_change_score(prev_gray, curr_gray)
                if score >= _SCENE_CHANGE_THR:
                    detected.append((t, score))
            prev_gray = curr_gray

    return detected


# ── pass 2: face detection + merge ───────────────────────────────────────────

def analyze_face_trajectory(
    video_path: Path,
    start_s: float,
    end_s: float,
    video_width: int,
    ffmpeg_binary: str = "ffmpeg",
) -> list[tuple[float, int | None, bool]]:
    """Return (t_in_clip, face_center_x | None, is_scene_change) per sample.

    Pass 1 detects scene changes at 10fps for precise timing.
    Pass 2 detects face positions at 2fps for crop decisions.

    Scene-change entries carry the precise 10fps timestamp so the snap
    keyframe lands on (or within 1–3 frames of) the actual cut frame,
    eliminating the crop lag visible with coarser sampling.
    """
    from clipforge.ffmpeg import run_ffmpeg
    import cv2

    # ── Pass 1: precise scene-change times ────────────────────────────────────
    sc_detections = _detect_scene_changes(video_path, start_s, end_s, ffmpeg_binary)
    sc_times_only = [t for t, _ in sc_detections]

    log.info(
        "  scene-detection pass: %d cuts found in %.0fs–%.0fs",
        len(sc_detections), start_s, end_s,
    )
    for sc_t, sc_score in sc_detections:
        log.info("    SC @ clip+%.2fs  (vid %.2fs)  score=%.3f", sc_t, start_s + sc_t, sc_score)

    # ── Pass 2: face positions at 2fps ─────────────────────────────────────────
    duration     = end_s - start_s
    detect_width = video_width // 2
    scale_back   = video_width / detect_width
    min_face_px  = max(20, detect_width // 40)
    fps_val      = 1.0 / _FACE_SAMPLE_INTERVAL_S   # 2.0

    with tempfile.TemporaryDirectory(prefix="clipforge_face_") as tmp:
        tmp_dir = Path(tmp)
        out_pat = str(tmp_dir / "frame_%06d.jpg")

        try:
            run_ffmpeg(
                [
                    "-y",
                    "-ss", f"{start_s:.3f}",
                    "-i", str(video_path),
                    "-t", f"{duration:.3f}",
                    "-vf", f"fps={fps_val},scale={detect_width}:-2",
                    "-q:v", "4",
                    out_pat,
                ],
                ffmpeg_binary=ffmpeg_binary,
            )
        except Exception as exc:
            log.warning("Face detection pass failed: %s — no face tracking", exc)
            return []

        frames      = sorted(tmp_dir.glob("frame_*.jpg"))
        face_samples: list[tuple[float, int | None]] = []

        for i, frame_path in enumerate(frames):
            t   = i * _FACE_SAMPLE_INTERVAL_S
            img = cv2.imread(str(frame_path))
            if img is None:
                face_samples.append((t, None))
                continue
            cx = _largest_face_center_x(img, min_face_px)
            if cx is not None:
                cx = int(cx * scale_back)
            face_samples.append((t, cx))

    # ── Merge: tag each 2fps sample with the most precise SC time in its window ─
    # The window for sample at time t is (t - _FACE_SAMPLE_INTERVAL_S, t].
    # We use the LATEST SC time in that window (closest to t = most accurate).
    # Each SC time can only be attributed to one face sample.
    sc_remaining = sorted(sc_times_only)
    result: list[tuple[float, int | None, bool]] = []
    sc_used: set[float] = set()

    for t, cx in face_samples:
        window_lo = t - _FACE_SAMPLE_INTERVAL_S
        candidates = [
            s for s in sc_remaining
            if window_lo < s <= t and s not in sc_used
        ]
        if candidates:
            precise_sc_t = max(candidates)   # latest = closest to actual cut
            sc_used.add(precise_sc_t)
            result.append((precise_sc_t, cx, True))
        else:
            result.append((t, cx, False))

    result.sort(key=lambda x: x[0])

    # ── per-frame log ──────────────────────────────────────────────────────────
    log.info(
        "┌─ Face trajectory  (clip %.0fs–%.0fs) ─────────────────────────────────",
        start_s, end_s,
    )
    log.info("│  clip-t  vid-t   SC?  face-x")
    for t, cx, is_sc in result:
        flag     = ">>> CUT <<<" if is_sc else ""
        face_str = str(cx) if cx is not None else "—"
        log.info(
            "│  %5.2fs  %6.2fs  %-3s  %s  %s",
            t, start_s + t, "YES" if is_sc else "no", face_str, flag,
        )
    log.info(
        "└─ %d face samples | %d with detection | %d scene changes",
        len(result),
        sum(1 for _, x, _ in result if x is not None),
        sum(1 for _, _, sc in result if sc),
    )
    return result


# ── crop expression builder ───────────────────────────────────────────────────

def build_crop_x_expr(
    trajectory: list[tuple[float, int | None, bool]],
    video_width: int,
    crop_w: int,
) -> str:
    """Build a variable-length crop-x ffmpeg expression from a face trajectory.

    Steps:
      1. Fill None face positions from nearest known detection, never crossing
         scene-change boundaries — the new scene's face comes from frames
         after the cut, not from the previous speaker.
      2. Adaptive smoothing: EWMA for small moves, discard for 15–40 % jumps
         without a scene change (outlier rejection), instant snap for > 40 %
         or a scene change.
      3. Convert smoothed face X to crop x-offsets.
      4. Emit a keyframe ONLY when the offset changes by ≥ _MIN_CROP_DELTA
         pixels AND at most once per second for smooth changes (snaps always
         emit immediately).
      5. Encode as piecewise linear (smooth) + step (snap).
    """
    max_x        = video_width - crop_w
    default_x    = max_x // 2
    threshold_px = int(video_width * _JUMP_THRESHOLD)
    outlier_px   = int(video_width * _OUTLIER_THRESHOLD)

    if not trajectory:
        return str(default_x)

    raw_xs      = [x for _, x, _ in trajectory]
    times       = [t for t, _, _ in trajectory]
    scene_flags = [sc for _, _, sc in trajectory]

    # ── 1. fill Nones, respecting scene-change boundaries ─────────────────────
    # Forward fill resets at scene changes so the old speaker never bleeds into
    # the new scene.  A scene-change frame with no detection stays None here
    # and gets filled by the backward pass from the first post-cut detection.
    filled: list[int | None] = [None] * len(raw_xs)
    last: int | None = None
    for i, (x, is_sc) in enumerate(zip(raw_xs, scene_flags)):
        if is_sc:
            last = None   # camera cut — start fresh
        if x is not None:
            last = x
        filled[i] = last

    # Backward fill: provides the first post-cut face to scene-change frames
    # that still have no detection.  Stops at scene-change boundaries so it
    # cannot contaminate the previous scene.
    last = None
    for i in range(len(filled) - 1, -1, -1):
        if filled[i] is not None:
            last = filled[i]
        elif last is not None:
            filled[i] = last
        if scene_flags[i]:
            # i is the first frame of a new scene — values from i onward must
            # not bleed back into the previous scene (frames i-1, i-2, …).
            last = None

    filled = [x if x is not None else video_width // 2 for x in filled]

    # ── 2. adaptive smooth + outlier rejection ────────────────────────────────
    smoothed_x: list[int] = []
    snap_flags: list[bool] = []
    prev_x: int | None = None

    for raw_x, is_sc in zip(filled, scene_flags):
        if prev_x is None:
            smoothed_x.append(raw_x)
            snap_flags.append(False)
            prev_x = raw_x
            continue

        delta = abs(raw_x - prev_x)

        if is_sc:
            # Scene change — snap directly to the new scene's face.
            # Thanks to boundary-aware fill, raw_x is already the first
            # face in the new scene (or centre if none detected).
            new_x   = raw_x
            is_snap = True
        elif delta >= threshold_px:
            # > 40 % jump with no SC — treat as speaker switch
            new_x   = raw_x
            is_snap = True
        elif delta >= outlier_px:
            # 15–40 % jump without SC — almost certainly a bad detection.
            # Hold current smoothed position and discard this sample.
            new_x   = prev_x
            is_snap = False
        else:
            # Normal movement — EWMA drift
            new_x   = int(_EWMA_ALPHA * raw_x + (1 - _EWMA_ALPHA) * prev_x)
            is_snap = False

        smoothed_x.append(new_x)
        snap_flags.append(is_snap)
        prev_x = new_x

    # ── 3 & 4. convert to offsets and emit variable keyframes ─────────────────
    keyframes: list[tuple[float, int, bool]] = []
    last_offset: int | None = None
    last_smooth_t: float    = -999.0
    decisions: list[str]    = []

    for i, (t, raw_x, is_sc, sx, is_snap) in enumerate(
        zip(times, filled, scene_flags, smoothed_x, snap_flags)
    ):
        offset = max(0, min(max_x, sx - crop_w // 2))

        # Warn when the face is so close to the edge that the crop is clamped —
        # the speaker will appear off-centre in the output.
        face_in_crop = raw_x - offset
        if face_in_crop < crop_w * 0.25 or face_in_crop > crop_w * 0.75:
            log.debug(
                "  face near edge at t=%.2fs: face_x=%d offset=%d → position %.0f%% across crop",
                t, raw_x, offset, 100 * face_in_crop / crop_w,
            )

        if last_offset is None:
            keyframes.append((t, offset, False))
            last_offset   = offset
            decisions.append(f"INIT  offset={offset}")

        elif is_snap and is_sc:
            delta_px = abs(offset - last_offset)
            keyframes.append((t, offset, True))
            last_offset   = offset
            last_smooth_t = t - _MIN_SMOOTH_INTERVAL_S  # allow smooth right after cut
            decisions.append(f"SNAP(scene)  face={raw_x}→offset={offset}  Δ={delta_px}px")

        elif is_snap:
            delta_px  = abs(offset - last_offset)
            prev_raw  = filled[i - 1] if i > 0 else raw_x
            delta_raw = abs(raw_x - prev_raw)
            keyframes.append((t, offset, True))
            last_offset   = offset
            last_smooth_t = t - _MIN_SMOOTH_INTERVAL_S
            decisions.append(
                f"SNAP(face-jump={delta_raw}px>{threshold_px}px)  "
                f"face={raw_x}→offset={offset}  Δ={delta_px}px"
            )

        elif (abs(offset - last_offset) >= _MIN_CROP_DELTA
              and t - last_smooth_t >= _MIN_SMOOTH_INTERVAL_S):
            delta_px = abs(offset - last_offset)
            keyframes.append((t, offset, False))
            last_offset   = offset
            last_smooth_t = t
            decisions.append(
                f"smooth  face={raw_x}→smoothed={sx}→offset={offset}  Δ={delta_px}px"
            )

        else:
            delta_px = abs(offset - last_offset)
            if delta_px >= _MIN_CROP_DELTA:
                reason = f"rate-limited ({t - last_smooth_t:.1f}s since last smooth)"
            else:
                reason = f"Δ={delta_px}px < {_MIN_CROP_DELTA}px"
            decisions.append(f"HELD   face={raw_x}→smoothed={sx}  {reason}")

    # ── decision table ─────────────────────────────────────────────────────────
    log.info(
        "┌─ Smoother decisions  "
        "(jump_thr=%dpx  outlier_thr=%dpx  min_delta=%dpx  "
        "max_smooth_rate=1/%.0fs  alpha=%.1f) ──",
        threshold_px, outlier_px, _MIN_CROP_DELTA, _MIN_SMOOTH_INTERVAL_S, _EWMA_ALPHA,
    )
    log.info("│  clip-t   action")
    for t, decision in zip(times, decisions):
        log.info("│  %5.2fs   %s", t, decision)
    log.info(
        "└─ Keyframes emitted: %d  (%d snaps  %d smooth  %d held)",
        len(keyframes),
        sum(1 for _, _, s in keyframes if s),
        sum(1 for _, _, s in keyframes if not s),
        len(decisions) - len(keyframes),
    )

    if len(keyframes) == 1:
        return str(keyframes[0][1])

    # ── 5. build piecewise ffmpeg expression ──────────────────────────────────
    # Build right-to-left:
    # • smooth keyframe → linear interpolation from x0 to x1
    # • snap   keyframe → hold x0 until t1, then step to x1
    _, x_last, _ = keyframes[-1]
    expr = str(x_last)

    for i in range(len(keyframes) - 2, -1, -1):
        t0, x0, _       = keyframes[i]
        t1, x1, is_snap = keyframes[i + 1]

        if is_snap:
            seg = str(x0)                               # hold until the cut
        else:
            dt    = t1 - t0
            slope = (x1 - x0) / dt if dt > 0 else 0
            seg   = f"{x0}{slope:+.4f}*(t-{t0:.3f})"   # linear drift

        expr = f"if(lt(t,{t1:.3f}),{seg},{expr})"

    t0, x0, _ = keyframes[0]
    if t0 > 0:
        expr = f"if(lt(t,{t0:.3f}),{x0},{expr})"

    # ffmpeg filtergraph treats bare commas as filter separators —
    # escape all commas inside filter option values.
    return expr.replace(",", r"\,")
