"""Pack local orthographic renders of a humanoid action. The caller owns the mesh adapter."""
from hashlib import sha256
import json
from math import ceil, cos, radians, sin
from pathlib import Path

import numpy as np
from PIL import Image

HEADINGS = dict(S=0, SO=45, O=90, NO=135, N=180, NE=225, E=270, SE=315)


def key_ticks(action, n):
    """Pilot sampling. Preserve the strike, both knee contacts and the end of the action."""
    if action == 'walk' and n == 62:
        return np.rint(np.arange(16)*62/16).astype(int).tolist()
    if action == 'attack' and n == 127:
        return [0,4,8,12,15,19,23,27, 30,34,38,42,46,50,53,56, 59,61,
                *range(63,78),79,81,83,85,88,91,94,97,100,104,108,112,116,121,126]
    if action == 'death' and n == 97:
        return [0,5,9,12,15,18,20,22,24,26,28,29,30,31,32,33,34,35,36,37,39,41,
                44,47,51,55,60,65,71,77,84,90]
    return list(range(n))


def export_sheet(data, draw, folder, direction, *, elevation=26., size=192,
                 pixels_per_cm=.625, pivot=None, columns=8, ticks=None):
    """draw(tick, azimuth, elevation, size, pixels_per_cm, pivot) returns an in-place RGBA render."""
    folder = Path(folder)
    name = str(data['action'])
    if name not in ('walk', 'attack', 'death') or direction not in HEADINGS:
        raise ValueError('unknown action or heading')
    fps = float(data['fps'])
    n = len(data['pelvis'])
    travel = np.asarray(data['travel_cm'], dtype=float)
    events = json.loads(str(data['events']))
    loop = bool(data['loop'])
    if loop != (name == 'walk') or travel.shape != (n,) or not np.isfinite(travel).all():
        raise ValueError('invalid playback or travel')
    pivot = tuple(pivot) if pivot is not None else (size/2, round(size*154/192))
    if (len(pivot) != 2 or min(pivot) <= 0 or max(pivot) >= size
            or not np.isfinite([fps, *pivot, pixels_per_cm]).all() or min(fps, pixels_per_cm, columns) <= 0
            or not 0 <= elevation < 90):
        raise ValueError('invalid sheet geometry or frequency')
    seq = key_ticks(name, n) if ticks is None else list(ticks)
    if (not seq or any(type(i) is not int for i in seq) or seq != sorted(set(seq))
            or seq[0] != 0 or seq[-1] >= n or not set(events.values()).issubset(seq)):
        raise ValueError('missing event or invalid tick')
    if not loop and seq[-1] < n-1:
        for track in data.values():
            array = np.asarray(track)
            if array.shape == (n,4,4) and not np.allclose(array[seq[-1]:], array[-1], atol=.0001):
                raise ValueError('sample the final pose before holding')
        if not np.allclose(travel[seq[-1]:], travel[-1]):
            raise ValueError('sample the final displacement')
    az = HEADINGS[direction]
    r, h = radians(az), radians(elevation)
    axis = pixels_per_cm*np.array([-sin(r), cos(r)*sin(h)])
    rows = ceil(len(seq)/columns)
    pages = Image.new('RGBA', (size*columns, size*rows))
    frames = []
    hashes = []
    def ms(t):
        return round(1000*t/fps)
    stem = name+'-'+direction
    target = folder/(stem+'.png')
    info = folder/(stem+'.json')
    if target.exists() or info.exists():
        raise FileExistsError('use a fresh folder')
    for j, tick in enumerate(seq):
        image = draw(tick, az, elevation, size, pixels_per_cm, pivot)
        if image.mode != 'RGBA' or image.size != (size,size):
            raise ValueError('expected an RGBA cell with the shared scale')
        bounds = image.getchannel('A').getbbox()
        if not bounds or min(bounds[0],bounds[1],size-bounds[2],size-bounds[3]) < 2:
            raise ValueError(f'empty or clipped sprite at tick {tick}')
        x, y = j%columns*size, j//columns*size
        pages.paste(image, (x,y))
        hashes.append(sha256(image.tobytes()).digest())
        end = seq[j+1] if j+1 < len(seq) else n
        frames.append(dict(index=j, frame=dict(x=x,y=y,w=size,h=size), tick=tick,
                           durationTicks=end-tick, durationMs=ms(end)-ms(tick),
                           rootPx=np.round(axis*(travel[tick]-travel[0]),5).tolist()))
    meta = dict(image=target.name, format='RGBA8', action=name, direction=direction,
                projection='orthographic', azimuthDeg=az, elevationDeg=elevation,
                pixelsPerCm=pixels_per_cm, origin='top-left', pivotPx=list(pivot),
                cellPx=size, rows=rows, columns=columns, ticksPerSecond=fps, durationTicks=n,
                loop=loop, terminal=bool(data.get('terminal', False)),
                events={k:dict(tick=v, index=seq.index(v)) for k,v in events.items()})
    if loop:
        meta['cycleTravelPx'] = np.round(axis*float(data['stride']),5).tolist()
    for key in ('trigger', 'variant', 'outcome'):
        if key in data:
            meta[key] = str(data[key])
    folder.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as f:
        pages.save(f, format='PNG')
    with Image.open(target) as decoded:
        for i, digest in enumerate(hashes):
            x,y = i%columns*size, i//columns*size
            cell = decoded.crop((x,y,x+size,y+size))
            if sha256(cell.tobytes()).digest() != digest:
                raise ValueError('decoded cell mismatch')
    meta['sha256'] = sha256(target.read_bytes()).hexdigest()
    result = dict(meta=meta, frames=frames)
    with info.open('x', encoding='utf-8') as f:
        json.dump(result, f, indent=2, allow_nan=False)
    return result
