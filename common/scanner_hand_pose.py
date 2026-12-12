"""Extract hand geometry when original and mirrored landmarks agree."""
from pathlib import Path
import math
import re
import numpy as np
from PIL import Image


def read_views(rgb, detect, origin=(0,0), *, count=2):
    views=[]
    for mirrored in (False,True):
        h,w=rgb.shape[:2]
        points=detect(np.ascontiguousarray(rgb[:,::-1] if mirrored else rgb))
        view=[]
        for hand in points:
            arr=np.array([[(1-p.x if mirrored else p.x)*w,p.y*h] for p in hand])+origin
            view.append(arr)
        views.append(sorted(view,key=lambda v:v[12,0]))
    return np.array(views) if all(len(v)==count for v in views) else None


_ORIENTATIONS = (
    "toward frame-right", "diagonally up toward frame-right", "almost straight up",
    "diagonally up toward frame-left", "toward frame-left", "diagonally down toward frame-left",
    "almost straight down", "diagonally down toward frame-right",
)


def _orientation(axis):
    angle = math.degrees(math.atan2(-axis[1], axis[0])) % 360
    if min(angle, 360 - angle) <= 40:
        return _ORIENTATIONS[0], angle
    if abs(angle - 180) <= 40:
        return _ORIENTATIONS[4], angle
    if abs(angle - 90) <= 25:
        return _ORIENTATIONS[2], angle
    if abs(angle - 270) <= 25:
        return _ORIENTATIONS[6], angle
    return _ORIENTATIONS[int((angle + 22.5) // 45) % 8], angle


def directions(rgb,detect):
    size=np.array([rgb.shape[1],rgb.shape[0]])
    views=read_views(rgb,detect)
    if views is None:
        return None
    def consistent(data):
        return data is not None and np.linalg.norm((data[0]-data[1])/size,axis=2).max()<=.055
    if not consistent(views):
        points=views.reshape(-1,2)
        span=np.ptp(points,axis=0)
        x,y=np.maximum(0,points.min(axis=0)-.6*span).round().astype(int)
        r,b=np.minimum(size,points.max(axis=0)+.6*span).round().astype(int)
        if r<=x or b<=y:
            return None
        views=read_views(rgb[y:b,x:r],detect,(x,y))
        if not consistent(views):
            return None
    hands=np.mean(views,axis=0)
    result=[]
    for hand in hands:
        straight=0
        for start in (5,9,13,17):
            lengths=np.linalg.norm(np.diff(hand[start:start+4],axis=0),axis=1)
            if lengths.sum()>1 and np.linalg.norm(hand[start+3]-hand[start])>.88*lengths.sum():
                straight+=1
        axis=hand[12]-hand[0]
        if straight<3 or np.linalg.norm(axis)<2:
            return None
        direction,angle=_orientation(axis)
        result.append(dict(direction=direction,wrist=(hand[0]/size).round(4).tolist(),angle=round(angle,1)))
    if np.max(abs(np.subtract(result[0]["wrist"],result[1]["wrist"])))>.06:
        return None
    return result


def _landmark_analysis(image, inspect, max_side=None):
    try:
        import folder_paths
        import mediapipe as mp
        from mediapipe.tasks import python
        from mediapipe.tasks.python import vision
    except ImportError:
        return None
    relative=Path("comfyui_controlnet_aux/src/custom_controlnet_aux/mesh_graphormer/hand_landmarker.task")
    roots=[*map(Path,folder_paths.get_folder_paths("custom_nodes")),Path(folder_paths.__file__).resolve().parent/"custom_nodes"]
    model=next((root/relative for root in roots if (root/relative).is_file()),None)
    if model is None:
        return None
    options=vision.HandLandmarkerOptions(base_options=python.BaseOptions(model_asset_buffer=model.read_bytes()),
                                         num_hands=3,min_hand_detection_confidence=.45,min_hand_presence_confidence=.45)
    rgb=image[0,:,:,:3].detach().clamp(0,1).mul(255).round().byte().cpu().numpy()
    if max_side and max(rgb.shape[:2]) > max_side:
        frame = Image.fromarray(rgb)
        frame.thumbnail((max_side, max_side), Image.Resampling.BILINEAR)
        rgb = np.asarray(frame)
    try:
        with vision.HandLandmarker.create_from_options(options) as detector:
            return inspect(rgb, lambda arr: detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=arr)).hand_landmarks)
    except (RuntimeError,ValueError,OSError):
        return None


def _finger_states(hand):
    states = {}
    for digit, start in (("thumb", 1), ("index", 5), ("middle", 9), ("ring", 13), ("little", 17)):
        joints = hand[start:start + 4]
        span = float(np.linalg.norm(joints[-1] - joints[0]))
        length = float(np.linalg.norm(np.diff(joints, axis=0), axis=1).sum())
        if length < 8:
            continue
        if span / length >= .9:
            states[digit] = _orientation(joints[-1] - joints[0])[0]
        elif span / length <= .58:
            states[digit] = "curled"
    return states


def single_hand_geometry(rgb, detect):
    views = read_views(rgb, detect, count=1)
    if views is None:
        return None
    direct, mirrored = views[:, 0]
    size = np.array([rgb.shape[1], rgb.shape[0]])
    if np.prod(np.ptp(direct, axis=0) / size) < .04:
        return None
    if np.linalg.norm((direct - mirrored) / size, axis=1).max() > .045:
        return None
    direct_states, mirrored_states = _finger_states(direct), _finger_states(mirrored)
    agreed = {digit: state for digit, state in direct_states.items() if mirrored_states.get(digit) == state}
    return agreed if len(agreed) >= 3 else None


def single_hand_hint(image):
    """Provide frame-relative directions for a sufficiently large, stable hand."""
    data = _landmark_analysis(image, single_hand_geometry, max_side=768)
    if not data:
        return ""
    words = []
    thumb = data.pop("thumb", None)
    if thumb:
        words.append("The thumb curls inward." if thumb == "curled" else f"The thumb points {thumb}.")
    for state in dict.fromkeys(data.values()):
        fingers = [digit for digit, value in data.items() if value == state]
        names = " and ".join(fingers) if len(fingers) < 3 else ", ".join(fingers[:-1]) + " and " + fingers[-1]
        if len(fingers) == 1:
            words.append(f"The {names} finger curls inward." if state == "curled" else f"The {names} finger points {state}.")
        else:
            words.append(f"The {names} fingers curl inward." if state == "curled" else f"The {names} fingers point {state}.")
    return " ".join(words)


def measured_pose(scene,image):
    if not scene.pose or not re.search(r"\b(hands|wrists|palms|fingers)\b",scene.pose,re.I):
        return None
    data = _landmark_analysis(image, directions)
    if not data:
        return None
    clauses=re.split(r"(?<=[.!?])\s+|,\s+with\s+(?=(?:her|his|their)\s+(?:hands|fingers)\b)",scene.pose.strip(),flags=re.I)
    retained=[s.rstrip(".,")+"." for s in clauses if not re.search(r"\b(hands?|wrists?|palms?|fingers?|thumbs?)\b",s,re.I)]
    retained.append(f"One open hand reaches {data[0]['direction']} and the other points {data[1]['direction']}. Their wrists are close together.")
    value=" ".join(retained)
    return (value,data) if len(value)<=1800 else None
