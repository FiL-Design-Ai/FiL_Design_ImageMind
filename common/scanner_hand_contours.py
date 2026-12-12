"""Local contour proposals for adjacent, partially occluded hands."""
from functools import lru_cache
from pathlib import Path

import numpy as np


@lru_cache(maxsize=1)
def load_models(model_root):
    from segment_anything import SamPredictor, sam_model_registry
    from safetensors.torch import load_file
    from ultralytics import YOLO

    root = Path(model_root)
    hand = root / "ultralytics/bbox/hand_yolov8s.pt"
    sam = root / "sams/sam_vit_b_01ec64.safetensors"
    if not hand.is_file() or not sam.is_file():
        raise FileNotFoundError("Local hand detector or SAM weights absent")
    encoder = sam_model_registry["vit_b"]().eval()
    encoder.load_state_dict(load_file(str(sam)))
    return YOLO(hand), SamPredictor(encoder)


def iou(first, second):
    return float(np.count_nonzero(first & second) / max(np.count_nonzero(first | second), 1))


def proposals(rgb, detector, predictor):
    import cv2
    import torch

    height, width = rgb.shape[:2]
    boxes = detector.predict(rgb[:, :, ::-1].copy(), device="cpu", conf=.22, verbose=False)[0].boxes.xyxy.cpu().numpy()
    if not 1 <= len(boxes) <= 2:
        return [], None
    low, high = boxes[:, :2].min(axis=0), boxes[:, 2:].max(axis=0)
    span = high - low
    box = np.r_[np.maximum(0, low-.09*span), np.minimum([width, height], high+.09*span)]
    grid = np.array([(x,y) for y in np.linspace(low[1],high[1],8) for x in np.linspace(low[0],high[0],8)])
    predictor.set_image(rgb)
    points = torch.as_tensor(predictor.transform.apply_coords(grid,(height,width)),dtype=torch.float32)
    bounds = torch.as_tensor(predictor.transform.apply_boxes(box[None],(height,width)),dtype=torch.float32)
    candidates = []
    for batch in points.split(8):
        masks,scores,_ = predictor.predict_torch(batch[:, None],torch.ones((len(batch),1),dtype=torch.int),boxes=bounds.expand(len(batch),-1))
        for mask, score in zip(masks.flatten(0,1).numpy(), scores.flatten().tolist()):
            if score < .66 or not .07*np.prod(span) < mask.sum() < 1.1*np.prod(span):
                continue
            count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype("uint8"))
            if count < 2:
                continue
            component = 1+stats[1:,cv2.CC_STAT_AREA].argmax()
            if stats[component,cv2.CC_STAT_AREA] >= .88*mask.sum():
                candidates.append((score, labels==component))
    distinct = []
    for score, mask in sorted(candidates,key=lambda item:-item[0]):
        if not any(iou(mask, previous) > .88 for _,previous in distinct):
            distinct.append((score,mask))
    return distinct[:35], box.tolist()


def paired_masks(direct, reflected):
    matches=[]
    for score, mask in direct:
        if not reflected:
            break
        other_score, other = max(reflected,key=lambda item:iou(mask,item[1]))
        agreement=iou(mask,other)
        if agreement >= .69:
            matches.append((min(score,other_score)*agreement,mask & other,agreement))
    return sorted(matches,key=lambda item:-item[0])


def split_at_wrists(predictor, rgb, group, known=None):
    """Ask SAM for each lobe using opposite points on the lower hand contour."""
    y,x=np.where(group)
    height,width=group.shape
    box=np.array([x.min()-4,y.min()-4,x.max()+4,y.max()+4]).clip([0,0,0,0],[width,height,width,height])
    cutoff=np.quantile(y,.69)
    bottom_x=x[y>=cutoff]
    middle=np.median(bottom_x)
    marks=[]
    for direction in (-1,1):
        pool=(y>=cutoff)&((x-middle)*direction>0)
        if pool.sum()<10:
            return None
        marks.append([np.median(x[pool]), np.median(y[pool])])
    import cv2
    predictor.set_image(rgb)
    if known is not None:
        palm=known[[0,5,9,13]].mean(axis=0)
        front_index=int(np.argmin(np.linalg.norm(np.asarray(marks)-palm,axis=1)))
        candidates, scores,_=predictor.predict(
            point_coords=np.array([palm, known[9], marks[1-front_index]]),
            point_labels=np.array([1,1,0]),box=box,multimask_output=True)
        for i in scores.argsort()[::-1]:
            a = candidates[i] & group
            if not .34 < a.sum()/group.sum() < .82:
                continue
            remainder=(group & ~a).astype("uint8")
            count, labels, stats, _=cv2.connectedComponentsWithStats(remainder)
            if count<2:
                continue
            b = labels==(1+stats[1:,cv2.CC_STAT_AREA].argmax())
            if b.sum()>.18*group.sum() and (a|b).sum()>.91*group.sum():
                return [a,b] if front_index==0 else [b,a]
    regions=[]
    for index in (0,1):
        proposals,scores,_=predictor.predict(point_coords=np.array(marks),
            point_labels=np.array([1-index,index]),box=box,multimask_output=True)
        valid=[]
        for mask,score in zip(proposals,scores):
            subset=mask & group
            if .18 < subset.sum()/group.sum() < .77 and subset.sum() > .85*mask.sum():
                count, labels, stats, _ = cv2.connectedComponentsWithStats(subset.astype("uint8"))
                if count>1:
                    region=labels==(1+stats[1:,cv2.CC_STAT_AREA].argmax())
                    if region.sum()>.85*subset.sum():
                        valid.append((score,region))
        if not valid:
            return None
        regions.append(max(valid,key=lambda item:item[0])[1])
    if (regions[0] & regions[1]).sum() > .18*min(m.sum() for m in regions):
        return None
    if (regions[0] | regions[1]).sum() < .74*group.sum():
        return None
    return regions


def hand_anchors(rgb, path):
    import mediapipe as mp
    from mediapipe.tasks import python
    from mediapipe.tasks.python import vision

    height,width=rgb.shape[:2]
    options=vision.HandLandmarkerOptions(base_options=python.BaseOptions(model_asset_path=str(path)),num_hands=2,
                                         min_hand_detection_confidence=.24,min_hand_presence_confidence=.25)
    with vision.HandLandmarker.create_from_options(options) as detector:
        output=detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=np.ascontiguousarray(rgb)))
    if len(output.hand_landmarks)!=1:
        return None
    return np.array([[p.x*width,p.y*height] for p in output.hand_landmarks[0]])


def read_hand_contours(rgb, model_root, anchor_path=None):
    detector, predictor = load_models(str(model_root))
    direct, box = proposals(rgb, detector, predictor)
    reverse, _ = proposals(rgb[:, ::-1].copy(), detector, predictor)
    reflected = [(score, mask[:, ::-1]) for score,mask in reverse]
    matches=paired_masks(direct,reflected)
    chosen=None
    if matches:
        group=matches[0][1]
        reflected_rgb=rgb[:, ::-1].copy()
        first_anchor=hand_anchors(rgb,anchor_path) if anchor_path else None
        second_anchor=hand_anchors(reflected_rgb,anchor_path) if anchor_path else None
        first=split_at_wrists(predictor,rgb,group,first_anchor)
        second=split_at_wrists(predictor,reflected_rgb,group[:, ::-1],second_anchor)
        if first is not None and second is not None:
            aligned=[mask[:, ::-1] for mask in reversed(second)]
            agreements=[iou(a,b) for a,b in zip(first,aligned)]
            if min(agreements)>=.72:
                chosen=(sum(agreements),[a&b for a,b in zip(first,aligned)],agreements)
    return chosen, matches, box


def describe_pair(result, box):
    _, masks, agreements = result
    hands = []
    span = np.array(box[2:])-box[:2]
    for mask in masks:
        ys,xs=np.nonzero(mask)
        lower = ys>=np.quantile(ys,.85)
        upper = ys<=np.quantile(ys,.28)
        wrist = [float(np.median(xs[lower])),float(np.median(ys[lower]))]
        end = [float(np.median(xs[upper])),float(np.median(ys[upper]))]
        hands.append({"wrist":wrist,"upper_contour":end})
    ordered=sorted(hands,key=lambda item:item["wrist"][0])
    if ordered[1]["wrist"][0]-ordered[0]["wrist"][0]<.16*span[0]:
        return None
    for side, hand in zip(("left","right"),ordered):
        dx,dy=np.subtract(hand["upper_contour"],hand["wrist"])
        if dy>-.2*span[1]:
            return None
        hand["wrist_side"]=side
        hand["reach"]="almost vertically" if abs(dx)<.24*abs(dy) else (
            "diagonally up toward frame-left" if dx<0 else "diagonally up toward frame-right")
    return {"hands":ordered,"mask_agreement":agreements}


def contour_pose(scene,image):
    """Run the optional local measurement only during a fresh image read."""
    import re
    if not scene.pose or not re.search(r"\b(hands|wrists|palms|fingers)\b",scene.pose,re.I):
        return None, None
    import torch
    import folder_paths
    anchor=Path(folder_paths.__file__).resolve().parent/"custom_nodes/comfyui_controlnet_aux/src/custom_controlnet_aux/mesh_graphormer/hand_landmarker.task"
    frame=image[0,:,:,:3].detach().clamp(0,1).mul(255).round().byte().cpu().numpy()
    threads=torch.get_num_threads()
    try:
        if threads>6:
            torch.set_num_threads(6)
        result,matches,box=read_hand_contours(frame,folder_paths.models_dir,anchor if anchor.is_file() else None)
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        return None, {"status":"unavailable","error":type(error).__name__}
    finally:
        if threads>6:
            torch.set_num_threads(threads)
    details={"status":"ambiguous","hand_region":box,"matched_masks":len(matches)}
    measured=describe_pair(result,box) if result and box else None
    if not measured:
        return None, details
    # Preserve the broader observation. Add the contour-supported relation once.
    left,right=(hand["reach"] for hand in measured["hands"])
    pose=scene.pose.rstrip(".")+"." + (
        f" Two bent forearms meet at the grip. From the cuff at frame-left, one hand rises {left}. "
        f"From the cuff at frame-right, the other hand rises {right}. The hands sit close together, where their inner outlines meet."
    )
    return pose, {**details,**measured,"status":"paired"}
