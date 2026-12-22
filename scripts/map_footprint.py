"""Measure a planted construction against native road alpha, in map pixels (+Y down)."""
from pathlib import Path
import argparse
import json
import math
import numpy as np
from PIL import Image


def coverage(center, path, radius):
    if len(path)<2 or not math.isfinite(radius) or radius<0:
        raise ValueError("Expected road polyline and non-negative radius")
    best=math.inf
    covered=length=0.
    intervals=[]
    for a,b in zip(path,path[1:]):
        dx,dy=b[0]-a[0],b[1]-a[1]
        if not all(map(math.isfinite,(*a,*b))):
            raise ValueError("Non-finite road coordinates")
        size=math.hypot(dx,dy)
        if size==0:
            continue
        x,y=center[0]-a[0],center[1]-a[1]
        along=(x*dx+y*dy)/size
        perp=abs(x*dy-y*dx)/size
        best=min(best, math.hypot(perp,along-min(size,max(0.,along))))
        if perp<radius:
            span=math.sqrt(radius**2-perp**2)
            start,end=max(0.,along-span),min(size,along+span)
            if end>start:
                intervals.append([length+start,length+end])
                covered+=end-start
        length+=size
    if length==0:
        raise ValueError('Empty route')
    return dict(axis_distance=best,covered_length=covered,intervals=intervals)


def footprint(road, building, position, pivot, threshold=128, tolerance=0, path=None, radius=None):
    if not (0<=threshold<=254 and type(tolerance) is int and tolerance>=0
            and all(type(v) is int for v in (*position,*pivot))):
        raise ValueError("Expected integral native coordinates and valid alpha settings")
    x,y=position[0]-pivot[0],position[1]-pivot[1]
    if not (x>=0 and y>=0 and x+building.width<=road.width and y+building.height<=road.height):
        raise ValueError("Cropped footprint")
    def mask(image):
        if image.mode not in ('RGBA','LA','L'):
            raise ValueError("A native alpha or grayscale mask is required")
        return np.asarray(image if image.mode=='L' else image.getchannel('A'))>threshold
    active=mask(building)
    if not active.any():
        raise ValueError("Empty footprint")
    overlap=active & mask(road)[y:y+building.height,x:x+building.width]
    count=int(overlap.sum())
    report=dict(position=position,pivot=pivot,threshold=threshold,tolerance=tolerance,
                overlap=count,passed=count<=tolerance)
    if radius is not None or path is not None:
        if radius is None or path is None:
            raise ValueError('Specify path and radius together')
        report.update(coverage(position,path,radius))
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('road','building','placement'):
        parser.add_argument(key,type=Path)
    args=parser.parse_args()
    with Image.open(args.road) as road, Image.open(args.building) as building:
        data=footprint(road,building,**json.loads(args.placement.read_text(encoding='utf-8-sig')))
    print(json.dumps(data,indent=2))
    raise SystemExit(0 if data['passed'] else 1)
