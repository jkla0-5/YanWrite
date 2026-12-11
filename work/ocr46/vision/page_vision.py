"""Page geometry and handwriting layout from pixels, without text recognition."""

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageOps


@dataclass
class PageVision:
    rectified_rgb: np.ndarray
    clean_rgb: np.ndarray
    ink_mask: np.ndarray
    metadata: dict

    def crop_line(self, line_id, *, clean=True):
        line = next(item for item in self.metadata['lines'] if item['id'] == line_id)
        x0, y0, x1, y1 = line['bbox']
        image = self.clean_rgb if clean else self.rectified_rgb
        return image[y0:y1, x0:x1].copy()


def read_rgb(page):
    if isinstance(page, Image.Image):
        page = ImageOps.exif_transpose(page).convert('RGBA')
        backing = Image.new('RGBA', page.size, 'white')
        page = np.asarray(Image.alpha_composite(backing, page).convert('RGB'))
    if not isinstance(page, np.ndarray) or page.dtype != np.uint8 or page.ndim != 3 or page.shape[2] != 3:
        raise ValueError('Pass a PIL image or an RGB uint8 array')
    if min(page.shape[:2]) < 48:
        raise ValueError('The image is too small to locate handwriting')
    return np.ascontiguousarray(page)


def order_quad(points):
    points = np.asarray(points, dtype=np.float32).reshape(4, 2)
    center = points.mean(axis=0)
    angles = np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0])
    ordered = points[np.argsort(angles)]
    ordered = np.roll(ordered, -np.argmin(ordered.sum(axis=1)), axis=0)
    if not cv2.isContourConvex(ordered) or cv2.contourArea(ordered) < 16:
        raise ValueError('The four frame corners do not enclose a usable area')
    return ordered


def scan_frame(rgb):
    height, width = rgb.shape[:2]
    ratio = min(1.0, 1080 / max(height, width))
    scaled = cv2.resize(rgb, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA) if ratio < 1 else rgb
    h, w = scaled.shape[:2]
    bright = scaled.max(axis=2)
    mask = cv2.adaptiveThreshold(bright, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 8)
    closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    distance = cv2.distanceTransform(255 - closed, cv2.DIST_L2, 3)
    candidates = []
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:48]:
        proportion = cv2.contourArea(contour) / (h * w)
        if not 0.24 <= proportion <= 0.92:
            continue
        perimeter = cv2.arcLength(contour, True)
        for tolerance in (0.006, 0.012, 0.02):
            raw = cv2.approxPolyDP(contour, tolerance * perimeter, True)
            if len(raw) == 4 and cv2.isContourConvex(raw):
                break
        else:
            continue
        corners = order_quad(raw)
        sides = np.roll(corners, -1, axis=0) - corners
        lengths = np.linalg.norm(sides, axis=1)
        if lengths.min() < 0.31 * min(h, w) or lengths.max() / lengths.min() > 3.1:
            continue
        cosines = np.abs(np.sum(sides * np.roll(sides, -1, axis=0), axis=1) / (lengths * np.roll(lengths, -1)))
        if cosines.max() > 0.38:
            continue
        support = []
        for corner, side in zip(corners, sides):
            x, y = np.rint(corner + np.linspace(0.04, 0.96, 120)[:, None] * side).astype(int).T
            patch = distance[np.clip(y, 0, h-1), np.clip(x, 0, w-1)]
            support.append(float(np.mean(patch <= 2.2)))
        if min(support) >= 0.68:
            candidates.append((min(support) + 0.3 * np.mean(support) + 0.2 * proportion, corners))
    if not candidates:
        return None
    selected = max(candidates, key=lambda row: row[0])[1]
    return selected / np.float32([w / width, h / height])


def transform_quad(rgb, quad):
    h, w = rgb.shape[:2]
    if quad is None:
        return rgb.copy(), np.eye(3), np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    corners = order_quad(quad)
    if (corners < 0).any() or (corners[:, 0] >= w).any() or (corners[:, 1] >= h).any():
        raise ValueError('A frame corner is outside the original image')
    lengths = np.linalg.norm(np.roll(corners, -1, axis=0) - corners, axis=1)
    # Keep input corner order when it is already portrait. A guide-vote can correct 180° later.
    if max(lengths[0], lengths[2]) > 1.13 * max(lengths[1], lengths[3]):
        corners = np.roll(corners, -1, axis=0)
        lengths = np.roll(lengths, -1)
    width = max(1, round(max(lengths[0], lengths[2])))
    height = max(1, round(max(lengths[1], lengths[3])))
    to_page = cv2.getPerspectiveTransform(corners, np.float32([[0, 0], [width-1, 0],
                                                              [width-1, height-1], [0, height-1]]))
    return cv2.warpPerspective(rgb, to_page, (width, height), borderMode=cv2.BORDER_REPLICATE), to_page, corners


def red_pixels(rgb):
    red, green, blue = [channel.astype(np.int16) for channel in cv2.split(rgb)]
    # Ink-source hypotheses are deliberately conservative near red/black intersections.
    return (red - green >= 14) & (red - blue >= 11) & (red >= 94)


def clusters(flags):
    boundaries = np.flatnonzero(np.diff(np.pad(flags.astype(np.int8), (1, 1))))
    return list(zip(boundaries[::2], boundaries[1::2]))


def ruled_rows(rgb):
    mask = red_pixels(rgb)
    h, w = mask.shape
    # Nearby pixels from a gently curved printed rule can vote for the same row.
    thick = cv2.dilate(mask.astype(np.uint8), np.ones((max(5, round(h / 230) | 1), 1), np.uint8))
    weights = thick.sum(axis=1) / w
    candidates = clusters(weights >= 0.40)
    centers = []
    for top, end in candidates:
        if not (2 <= top < end <= h - 2) or end - top > 0.04 * h:
            continue
        rows, _ = np.nonzero(mask[top:end])
        if len(rows):
            centers.append(top + int(np.median(rows)))
    if len(centers) < 4:
        return [], mask
    period = float(np.median(np.diff(centers)))
    reliable = [y for i, y in enumerate(centers) if any(
        0 <= j < len(centers) and abs(abs(y - centers[j]) - period) <= period * 0.32 for j in (i-1, i+1))]
    return ([int(value) for value in reliable] if len(reliable) >= 4 else []), mask


def keep_ink(rgb, guides, reds):
    brightness = rgb.max(axis=2)
    clean = rgb.copy()
    h, w = reds.shape
    selection = np.zeros((h, w), bool)
    pitch = np.median(np.diff(guides)) if len(guides) >= 2 else h / 25
    guide_radius = max(3, round(pitch * 0.16))
    if guides:
        chroma = rgb[:, :, 0].astype(np.float32) - rgb[:, :, 1]
        more_red = chroma - cv2.GaussianBlur(chroma, (1, 15), 0) >= 3.7
        local_paper = cv2.morphologyEx(brightness, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        neutral_dark_ink = (local_paper.astype(np.int16) - brightness >= 52) & (chroma < 24)
        red_or_remnant = (reds | ((chroma >= 7) & more_red)) & ~neutral_dark_ink
        for baseline in guides:
            top, end = max(0, baseline - guide_radius), min(h, baseline + guide_radius + 1)
            selection[top:end] = red_or_remnant[top:end]
    if np.any(selection):
        # The brightest nearby neutral paper estimates the original paper colour.
        # Inpaint changes only the pixels flagged as printed red ruling.
        clean = cv2.inpaint(rgb, selection.astype(np.uint8), 2, cv2.INPAINT_TELEA)
    bright_after = clean.max(axis=2)
    block = max(15, round(min(h, w) / 24) | 1)
    ink = cv2.adaptiveThreshold(bright_after, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block, 8)
    # Adaptive thresholding alone hollows large opaque strokes. Contrast with
    # a wider paper estimate to keep a solid blackout solid for review.
    paper_window = max(17, round(pitch * 0.74) | 1)
    paper = cv2.morphologyEx(bright_after, cv2.MORPH_CLOSE,
                             cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (paper_window, paper_window)))
    opaque = (paper.astype(np.int16) - bright_after >= 51).astype(np.uint8)
    solid_width = max(5, round(pitch * 0.15) | 1)
    opaque = cv2.morphologyEx(opaque, cv2.MORPH_OPEN,
                              cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (solid_width, solid_width)))
    ink[opaque > 0] = 255
    # The outside edge is the rectified printed boundary, not handwriting.
    margin = max(3, round(min(h, w) * 0.012))
    ink[:, :margin] = ink[:, -margin:] = ink[:margin, :] = ink[-margin:, :] = 0
    return clean, ink, selection


def orientation_vote(ink, guides):
    if len(guides) < 5:
        return 0.0
    period = float(np.median(np.diff(guides)))
    span = max(2, round(period * 0.38))
    offset = max(2, round(period * 0.07))
    feature = (ink > 0).sum(axis=1)
    inside = [y for y in guides if span <= y < len(feature) - span]
    above = sum(int(feature[y-span:y-offset].sum()) for y in inside)
    below = sum(int(feature[y+offset:y+span].sum()) for y in inside)
    return (above - below) / max(1, above + below)


def bbox_polygon(bbox, transform):
    x0, y0, x1, y1 = bbox
    corners = np.float32([[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]])
    return cv2.perspectiveTransform(corners, transform)[0].round(2).tolist()


def meaningful_runs(mask, minimum_gap):
    groups = []
    for lo, hi in clusters(mask):
        if groups and lo - groups[-1][1] < minimum_gap:
            groups[-1] = (groups[-1][0], hi)
        else:
            groups.append((lo, hi))
    return groups


def layout_rows(ink, guides, inverse):
    h, w = ink.shape
    if guides:
        pitch = float(np.median(np.diff(guides)))
        offset = round(pitch * 0.23)
        bands = [(max(0, guides[i-1] + offset if i else round(y - pitch * 0.8)), min(h, y + offset), y)
                 for i, y in enumerate(guides)]
    else:
        projection = (ink > 0).sum(axis=1)
        runs = meaningful_runs(projection >= max(3, round(w * 0.011)), max(3, round(h / 220)))
        bands = [(max(0, lo - 3), min(h, hi + 3), hi) for lo, hi in runs if hi - lo >= 4]
        pitch = float(np.median([hi - lo for lo, hi, _ in bands])) * 1.55 if bands else h / 24
    lines = []
    for top, bottom, guide in bands:
        if bottom <= top:
            continue
        part = ink[top:bottom] > 0
        clearly_above = max(0, int(guide - top - pitch * 0.09))
        if (int(part.sum()) < max(20, pitch * pitch * 0.13)
                or guides and int(part[:clearly_above].sum()) < max(12, pitch * pitch * 0.035)):
            continue
        # Use the bodies of the letters to find word gaps. Descenders, dots and
        # faint guide remnants can join otherwise unrelated words in projection.
        if guides:
            core0 = max(0, round(guide - top - pitch * 0.51))
            core1 = min(len(part), round(guide - top - pitch * 0.10))
            body = part[core0:core1] if core1 > core0 else part
        else:
            body = part
        columns = body.sum(axis=0) >= 2
        groups = meaningful_runs(columns, max(3, round(pitch * 0.14)))
        words = []
        line_id = f'L{len(lines)+1}'
        for x0, x1 in groups:
            x0, x1 = max(0, x0 - 2), min(w, x1 + 2)
            fragment = part[:, x0:x1]
            point_rows, _ = np.nonzero(fragment)
            if len(point_rows) < max(4, pitch * 0.14) or x1-x0 < 2:
                continue
            y0, y1 = top + int(point_rows.min()), top + int(point_rows.max()) + 1
            bound = [int(x0), y0, int(x1), y1]
            words.append({'id': f'{line_id}W{len(words)+1}', 'bbox': bound, 'source_polygon': bbox_polygon(bound, inverse)})
        if not words:
            continue
        x0 = max(0, words[0]['bbox'][0] - max(4, round(pitch * 0.26)))
        x1 = min(w, words[-1]['bbox'][2] + max(4, round(pitch * 0.34)))
        bound = [x0, top, x1, bottom]
        lines.append({'id': line_id, 'bbox': bound, 'source_polygon': bbox_polygon(bound, inverse),
                      'baseline': int(guide), 'words': words})
    return lines, pitch


def x_overlap(lo, hi, bbox):
    return max(0, min(hi, bbox[2]) - max(lo, bbox[0]))


def stroke_support(ink, trace, distance):
    x0, y0, x1, y1 = trace
    x = np.arange(x0, x1 + 1)
    y = np.rint(np.linspace(y0, y1, len(x))).astype(int)
    offsets = np.arange(3, distance + 1)
    ups = ink[np.maximum(0, y[None] - offsets[:, None]), x[None]] > 0
    downs = ink[np.minimum(ink.shape[0] - 1, y[None] + offsets[:, None]), x[None]] > 0
    return min(float(ups.mean()), float(downs.mean())), min(float(ups.any(axis=0).mean()), float(downs.any(axis=0).mean()))


def strike_candidates(ink, line, pitch):
    left, top, right, bottom = line['bbox']
    baseline = line['baseline']
    y0, y1 = max(top, round(baseline - pitch * 0.45)), min(bottom, round(baseline - pitch * 0.062))
    if y1 <= y0:
        return []
    min_len = max(12, round(pitch * 0.44))
    segments = cv2.HoughLinesP(ink[y0:y1, left:right], 1, np.pi / 180, max(8, round(pitch * 0.23)),
                              minLineLength=min_len, maxLineGap=max(2, round(pitch * 0.044)))
    if segments is None:
        return []
    candidates = []
    for x0, y_start, x1, y_end in segments.reshape(-1, 4).tolist():
        if x0 > x1:
            x0, y_start, x1, y_end = x1, y_end, x0, y_start
        length = x1 - x0
        if length < min_len or abs(y_end - y_start) > 0.25 * length:
            continue
        trace = [left + x0, y0 + y_start, left + x1, y0 + y_end]
        x0, a, x1, b = trace
        density, continuation = stroke_support(ink, trace, max(7, round(pitch * 0.27)))
        if density < 0.108 or continuation < 0.37:
            continue
        overlaps = [(x_overlap(x0, x1, word['bbox']), word) for word in line['words']]
        overlap, target = max(overlaps, key=lambda row: row[0])
        bound = target['bbox']
        word_coverage = overlap / max(1, bound[2] - bound[0])
        if overlap < 0.55 * length or word_coverage < 0.30:
            continue
        mid_y = (a + b) / 2
        candidates.append({'trace': trace, 'line_id': line['id'], 'word': target, 'coverage': word_coverage,
                           'cross_ink': density, 'stroke_length': length, 'mid_y': mid_y,
                           'multiple_words': sum(n >= pitch * 0.16 for n, _ in overlaps) > 1})
    ranked = sorted(candidates, key=lambda hit: hit['stroke_length'] * (0.65 + hit['coverage']), reverse=True)
    groups = []
    for hit in ranked:
        for head, peers in groups:
            x0, _, x1, _ = hit['trace']
            if (x_overlap(x0, x1, head['trace']) >= 0.57 * min(hit['stroke_length'], head['stroke_length'])
                    and abs(hit['mid_y'] - head['mid_y']) <= pitch * 0.23):
                peers.append(hit)
                break
        else:
            groups.append((hit, []))
    output = []
    for best, peers in groups:
        x0, y_a, x1, y_b = best['trace']
        bbox = best['word']['bbox']
        extra_lane = any(abs(hit['mid_y'] - best['mid_y']) >= pitch * 0.065 for hit in peers)
        very_long = best['stroke_length'] >= pitch * 1.24 and best['cross_ink'] >= 0.24
        strong = (best['coverage'] >= 0.66 and best['cross_ink'] >= 0.14 and not best['multiple_words']
                  and (extra_lane or best['coverage'] >= 0.83 or very_long))
        pad = max(4, round(pitch * 0.16))
        bounds = [max(left, min(x0, bbox[0]) if strong else x0 - 3), max(top, min(y_a, y_b) - pad),
                  min(right, max(x1 + 1, bbox[2]) if strong else x1 + 4), min(bottom, max(y_a, y_b) + pad + 1)]
        output.append({'kind': 'strike', 'line_id': line['id'], 'word_ids': [best['word']['id']],
                       'bbox': bounds, 'stroke': best['trace'], 'confidence': 'high' if strong else 'review',
                       'needs_review': True, 'reason': 'stroke_through_letter_bodies',
                       'evidence': {'word_coverage': round(best['coverage'], 3), 'ink_on_both_sides': round(best['cross_ink'], 3),
                                    'multiple_strokes': extra_lane, 'multiple_word_overlap': best['multiple_words']}})
    return output


def obscured_regions(ink, lines, pitch):
    distance = cv2.distanceTransform(ink, cv2.DIST_L2, 3)
    core = (distance >= max(3.0, pitch * 0.103)).astype(np.uint8)
    _, _, statistics, _ = cv2.connectedComponentsWithStats(core, connectivity=8)
    output = []
    for cx, cy, cw, ch, area in statistics[1:].tolist():
        if area < pitch * pitch * 0.017 or cw < pitch * 0.13 or ch < pitch * 0.10:
            continue
        involved = [line for line in lines if line['bbox'][1] < cy + ch and cy < line['bbox'][3]
                    and x_overlap(cx, cx + cw, line['bbox'])]
        if not involved:
            continue
        line = max(involved, key=lambda row: min(cy + ch, row['bbox'][3]) - max(cy, row['bbox'][1]))
        pad = round(pitch * 0.18)
        bbox = [max(0, cx - pad), max(0, cy - pad), min(ink.shape[1], cx + cw + pad), min(ink.shape[0], cy + ch + pad)]
        output.append({'kind': 'occlusion', 'line_id': line['id'], 'related_line_ids': [item['id'] for item in involved],
                       'word_ids': [word['id'] for word in line['words'] if x_overlap(cx, cx + cw, word['bbox'])],
                       'bbox': bbox, 'confidence': 'review', 'needs_review': True,
                       'reason': 'dense_ink_across_rows' if len(involved) > 1 else 'dense_ink_may_obscure_letters'})
    return output


def crossing_regions(ink, lines, pitch, covered):
    _, _, regions, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    output = []
    for x, y, width, height, area in regions[1:].tolist():
        if height < pitch * 1.14 or width < pitch * 0.33 or area < pitch * pitch * 0.24:
            continue
        selected = [line for line in lines if y <= line['baseline'] < y + height
                    and x_overlap(x, x + width, line['bbox'])]
        if len(selected) < 2:
            continue
        # An insertion or dense-blackout candidate already explains this connected region.
        if any(x_overlap(x, x + width, hit['bbox']) > pitch * 0.24
               and y < hit['bbox'][3] and hit['bbox'][1] < y + height for hit in covered):
            continue
        involved = [line['id'] for line in selected]
        output.append({'kind': 'occlusion', 'line_id': selected[-1]['id'], 'related_line_ids': involved, 'word_ids': [],
                       'bbox': [x, y, x + width, y + height], 'confidence': 'review', 'needs_review': True,
                       'reason': 'connected_ink_crosses_baselines'})
    return output


def insertion_candidates(ink, lines, strikes, pitch):
    by_id = {line['id']: (index, line) for index, line in enumerate(lines)}
    output = []
    for strike in strikes:
        if strike['confidence'] != 'high':
            continue
        index, line = by_id[strike['line_id']]
        baseline = line['baseline']
        previous = lines[index - 1] if index else None
        left, start_y, right, _ = strike['bbox']
        x0, x1 = max(0, left - round(pitch * 0.14)), min(ink.shape[1], right + round(pitch * 0.62))
        y0 = max(0, round(baseline - pitch * 0.90),
                 (previous['baseline'] + round(pitch * 0.07)) if previous else 0)
        y1 = min(round(baseline - pitch * 0.30), start_y + round(pitch * 0.055))
        upper_end = min(y1, round(baseline - pitch * 0.60))
        if y1-y0 < pitch * 0.19 or upper_end <= y0:
            continue
        patch = ink[y0:y1, x0:x1] > 0
        upper = patch[:upper_end-y0]
        if upper.sum() < pitch * pitch * 0.036 or upper.any(axis=0).sum() < pitch * 0.45:
            continue
        columns = patch.sum(axis=0) >= max(3, round(pitch * 0.046))
        for lo, hi in meaningful_runs(columns, max(2, round(pitch * 0.11))):
            marks = patch[:, lo:hi]
            if (hi-lo < pitch * 0.51 or marks.sum() < pitch * pitch * 0.045 or x0 + hi < left
                    or upper[:, lo:hi].sum() < pitch * pitch * 0.035):
                continue
            rows = np.flatnonzero(marks.any(axis=1))
            if rows[-1] - rows[0] < pitch * 0.14:
                continue
            bounds = [x0 + int(lo), y0 + int(rows[0]), x0 + int(hi), y0 + int(rows[-1]) + 1]
            output.append({'kind': 'insertion', 'line_id': line['id'], 'word_ids': strike['word_ids'],
                           'bbox': bounds, 'confidence': 'review', 'needs_review': True,
                           'reason': 'compact_interlinear_ink_near_strike',
                           'anchored_word_id': strike['word_ids'][0], 'anchor_bbox': strike['bbox'],
                           'related_line_ids': [item['id'] for item in (previous, line) if item]})
    return output


def edit_regions(ink, lines, pitch, inverse, *, ruled):
    strikes = [hit for line in lines for hit in strike_candidates(ink, line, pitch)] if ruled else []
    insertions = insertion_candidates(ink, lines, strikes, pitch)
    obscure = obscured_regions(ink, lines, pitch)
    edits = strikes + insertions + obscure + (crossing_regions(ink, lines, pitch, insertions + obscure) if ruled else [])
    edits.sort(key=lambda hit: (hit['bbox'][1], hit['bbox'][0], hit['kind']))
    for number, hit in enumerate(edits, 1):
        hit['id'] = f'E{number}'
        hit['source_polygon'] = bbox_polygon(hit['bbox'], inverse)
        hit['word_id'] = hit['word_ids'][0] if len(hit['word_ids']) == 1 else None
        if 'anchor_bbox' in hit:
            hit['anchor_source_polygon'] = bbox_polygon(hit['anchor_bbox'], inverse)
    return edits


def isolated_insertions(ink, lines, pitch, inverse, known):
    """Locate detached ink near a word gap, keeping its placement advisory."""
    if len(lines) < 2 or pitch <= 0:
        return []
    _, _, components, _ = cv2.connectedComponentsWithStats(ink)
    x, y, width, height, area = components[1:].T
    minimum_ink = max(3, round(pitch * pitch * 0.0018))
    output = []
    for previous, line in zip(lines, lines[1:]):
        baseline = line['baseline']
        if not 0.78 * pitch <= baseline - previous['baseline'] <= 1.27 * pitch:
            continue
        # Use whole connected marks. A crop across a tall letter would turn its
        # upper stroke into a detached mark, especially in slanted handwriting.
        top = previous['baseline'] + round(pitch * 0.14)
        bottom = baseline - round(pitch * 0.39)
        inside = ((y >= top) & (y + height <= bottom) & (area >= minimum_ink)
                  & (x >= line['bbox'][0]) & (x + width <= line['bbox'][2]))
        fragments = sorted(components[1:][inside].tolist())
        groups = []
        for left, upper, w, h, count in fragments:
            right, lower = left + w, upper + h
            narrow = w * 1.7 <= h
            if (groups and left - groups[-1][2] <= pitch * 0.12
                    and lower >= groups[-1][1] and upper <= groups[-1][3]):
                group = groups[-1]
                group[1] = min(group[1], upper)
                group[2] = max(group[2], right)
                group[3] = max(group[3], lower)
                group[4] += count
                group[5] += 1
                group[6] += narrow
            else:
                groups.append([left, upper, right, lower, count, 1, int(narrow)])
        gaps = [(left, right) for left, right in zip(line['words'], line['words'][1:])
                if right['bbox'][0] - left['bbox'][2] >= pitch * 0.075]
        for left, upper, right, lower, count, units, narrow in groups:
            if (units < 2 or count < pitch * pitch * 0.014 or right - left < pitch * 0.27
                    or lower - upper < pitch * 0.115):
                continue
            if units == narrow == 2:
                # OCR handles ordinary raised quotes in the line itself.
                continue
            center = (left + right) / 2
            nearby = [(before, after) for before, after in gaps
                      if abs(center - (before['bbox'][2] + after['bbox'][0]) / 2) <= pitch * 0.4]
            if len(nearby) != 1:
                continue
            if any(e['kind'] == 'insertion' and e['line_id'] == line['id']
                   and x_overlap(left, right, e['bbox']) >= (right-left) / 2 for e in known):
                continue
            before, after = nearby[0]
            box = [left, upper, right, lower]
            gap = [before['bbox'][2], baseline - round(pitch * 0.46), after['bbox'][0], baseline]
            output.append({'id': f'G{len(output)+1}', 'kind': 'insertion', 'line_id': line['id'],
                           'related_line_ids': [previous['id'], line['id']], 'bbox': box,
                           'source_polygon': bbox_polygon(box, inverse), 'anchor_bbox': gap,
                           'anchor_source_polygon': bbox_polygon(gap, inverse),
                           'word_ids': [before['id'], after['id']], 'action': 'review_only',
                           'confidence': 'review', 'needs_review': True, 'reason': 'detached_ink_near_word_gap'})
    return output


def analyze_page(page, *, quad=None):
    """Return geometry, layout and visual edit candidates in rectified and original coordinates."""
    rgb = read_rgb(page)
    found = scan_frame(rgb) if quad is None else quad
    corrected, to_page, original_corners = transform_quad(rgb, found)
    guides, reds = ruled_rows(corrected)
    clean, ink, removed = keep_ink(corrected, guides, reds)
    vote = orientation_vote(ink, guides)
    flipped = vote < -0.20
    if flipped:
        h, w = corrected.shape[:2]
        half_turn = np.float64([[-1, 0, w-1], [0, -1, h-1], [0, 0, 1]])
        to_page = half_turn @ to_page
        corrected = cv2.rotate(corrected, cv2.ROTATE_180)
        clean = cv2.rotate(clean, cv2.ROTATE_180)
        ink = cv2.rotate(ink, cv2.ROTATE_180)
        guides = sorted(h - 1 - y for y in guides)
    inverse = np.linalg.inv(to_page)
    lines, pitch = layout_rows(ink, guides, inverse)
    warnings = []
    if found is None:
        warnings.append('frame_unconfirmed')
    if not guides or abs(vote) < 0.10:
        warnings.append('orientation_unconfirmed')
    if not guides:
        warnings.append('edit_layout_unconfirmed')
    if not lines:
        warnings.append('no_handwriting_detected')
    rotation = ['orientation_180_corrected'] if flipped else []
    h, w = corrected.shape[:2]
    edits = edit_regions(ink, lines, pitch, inverse, ruled=bool(guides))
    if guides:
        edits += isolated_insertions(ink, lines, pitch, inverse, edits)
    metadata = {'frame_found': found is not None, 'original_size': list(rgb.shape[1::-1]), 'rectified_size': [w, h],
                'source_quad': original_corners.round(2).tolist(), 'original_to_page': to_page.tolist(),
                'page_to_original': inverse.tolist(), 'guide_rows': guides, 'guide_pixels_removed': int(removed.sum()),
                'lines': lines, 'edits': edits,
                'warnings': warnings, 'processing': rotation, 'line_pitch': pitch}
    return PageVision(corrected, clean, ink, metadata)
