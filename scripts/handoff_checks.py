"""Check recorded Unity observations offline. This does not run or modify Unity."""
import argparse
import json
import math
from pathlib import Path


def clip_swap(before, after):
    keys=('prefab_guid','clip_guid','binding','initial_state')
    changes=[key for key in keys if not before[key] or before[key]!=after[key]]
    expected=after['expected_sprites']
    ms=after['frame_ms']
    if type(ms) is not int or ms<=0 or not expected:
        raise ValueError('A nonempty clip and a positive cadence are required')
    if not all(expected) or after['sampled_sprites']!=expected:
        changes.append('references')
    if after['duration_ms']!=ms*len(expected):
        changes.append('duration')
    for obj in after['instances']:
        if (not math.isfinite(obj['world_x']) or not obj['world_x'] or type(obj['flip_x']) is not bool
                or obj['file_direction'] not in ('left','right') or obj['requested'] not in ('left','right')):
            raise ValueError('Invalid axis-aligned sprite transform')
        mirrored=(obj['world_x']<0) != obj['flip_x']
        if mirrored != (obj['file_direction']!=obj['requested']):
            changes.append('mirror/'+obj['name'])
    if not after['instances']:
        changes.append('no_instances')
    return dict(passed=not changes,issues=changes,manual_play='pending')


def impact(record):
    release,arrival,last=(record[k] for k in ('release','arrival','last_visible'))
    damage=record['resolutions']
    contact=record['first_signal']
    tick=record['tick_ms']
    mode=record['mode']
    if (mode not in ('flight','instant') or any(type(t) not in (int,float) or not math.isfinite(t)
            for t in (release,arrival,last,contact,tick,*damage)) or tick<0 or arrival<release):
        raise ValueError('Invalid impact trace')
    issues=[]
    if len(damage)!=1:
        issues.append('resolution_count')
    else:
        if abs(damage[0]-contact)>tick:
            issues.append('life_signal_mismatch')
        if abs(damage[0]-(arrival if mode=='flight' else release))>tick:
            issues.append('resolution_time')
    if mode=='instant' and not record.get('trace'):
        issues.append('missing_trace')
    if contact<release or last+tick<contact and not record.get('alternate_signal'):
        issues.append('target_disappears_early')
    if not record['lethal'] and last+tick<arrival:
        issues.append('survivor_missing')
    return dict(passed=not issues,issues=issues,mode=mode,lethal=record['lethal'])


def crowd(actors):
    if not actors or len({a['id'] for a in actors})!=len(actors):
        raise ValueError('Unique actors required')
    touches=[a['id']+'/'+a['hand'] for a in actors if a['touches_door'] and a['phase']=='contact']
    obscured=[a['id'] for a in actors if a['bar_obscured']]
    coincident=len({tuple(a['support']) for a in actors})<len(actors)
    return dict(door_contacts=touches,hidden_bars=obscured,coincident=coincident,
                review=bool(obscured or coincident or len(touches)!=1 or any(not a['support_visible'] for a in actors)))


def check(data):
    result={}
    if 'clip' in data:
        result['clip']=clip_swap(**data['clip'])
    if 'impacts' in data:
        result['impacts']=[impact(t) for t in data['impacts']]
    if 'crowds' in data:
        result['crowds']=[crowd(actors) for actors in data['crowds']]
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('observations',type=Path)
    report=check(json.loads(parser.parse_args().observations.read_text(encoding='utf-8-sig')))
    print(json.dumps(report,indent=2))
    raise SystemExit(int(not report.get('clip',{}).get('passed',True) or
                         any(not item['passed'] for item in report.get('impacts',[]))))
