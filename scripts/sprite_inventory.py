"""Read-only local evidence by direction. Each input explicitly names its path and view."""
import argparse
from collections import defaultdict
from pathlib import Path
import json
import re
import subprocess

from PIL import Image
import sprite_view_guides as guides
from sheet_workflow_state import sha_file
from sheet_video import resolve_ffmpeg
from generic_sprite_images import alpha_measurements


def video(path,ffmpeg=None):
    # Decode all images to a null sink, with no audio, network or remote transports.
    cmd=[resolve_ffmpeg(ffmpeg),'-hide_banner','-nostdin','-protocol_whitelist','file',
         '-xerror','-i',str(path),'-map','0:v:0','-an','-vf','showinfo','-f','null','-']
    process=subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=120)
    info=process.stderr.decode('utf8',errors='replace')
    samples=re.findall(r'\bn:\s*\d+\s+pts:.*?pts_time:\s*(\S+).*?fmt:(\w+).*?\bs:(\d+)x(\d+)',info)
    if process.returncode or not samples:
        raise ValueError('Video decoding failed')
    rate=re.search(r'frame_rate:\s*(\d+)/(\d+)',info)
    seconds=[float(item[0]) for item in samples]
    return dict(size=[int(n) for n in samples[0][2:]],frames=len(samples),
                fps=int(rate[1])/int(rate[2]) if rate and int(rate[2]) else None,
                timestamps_seconds=seconds,alpha=any(row[1].startswith(('rgba','bgra','argb','abgr','yuva','gbrap','ya')) for row in samples))


def inspect(path,ffmpeg=None):
    path=Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError('Explicit local media file required')
    before=sha_file(path)
    if path.suffix.lower() in ('.mov','.mp4','.webm','.mkv','.avi'):
        details=video(path,ffmpeg)
    else:
        with Image.open(path) as im:
            delays=[]
            has_alpha=False
            for i in range(im.n_frames):
                im.seek(i)
                has_alpha|=im.convert('RGBA').getchannel('A').getextrema()[0]<255
                delays.append(im.info.get('duration'))
            details=dict(size=list(im.size),frames=im.n_frames,delays_ms=delays,alpha=has_alpha)
            if im.n_frames==1:
                details['alpha_review']=alpha_measurements(im)
    if before!=sha_file(path):
        raise ValueError('Media changed during inventory')
    return dict(path=str(path.resolve()),sha256=before,**details)


def inventory(original_sha256,entries,ffmpeg=None):
    if not re.fullmatch('[0-9a-f]{64}',original_sha256):
        raise ValueError('Use lowercase SHA-256')
    views=defaultdict(list)
    for item in entries:
        view=item['view']
        if view not in guides.VIEWS:
            raise ValueError('Unknown view')
        row=inspect(item['path'],ffmpeg)
        receipt=item.get('receipt')
        state='missing_receipt'
        if item.get('source_sha256',original_sha256)!=original_sha256:
            state='different_source'
        elif receipt:
            try:
                report=guides._read_receipt(Path(receipt))
                if report['original_sha256']!=original_sha256:
                    state='different_source'
                elif report['orientation']!=view or report.get('decision')=='reject':
                    state='wrong_view_or_rejected'
                else:
                    guides._validate(report,original_sha256,row['sha256'],row['size'])
                    if sha_file(Path(receipt).parent/'guide.png')!=row['sha256']:
                        raise ValueError('Receipt bytes differ')
                    state='matched_guide'
            except (ValueError,OSError,KeyError,TypeError):
                state='invalid_receipt'
        row.update(receipt=receipt,provenance=state,visual_review='pending')
        views[view].append(row)
    return dict(original_sha256=original_sha256,views=dict(views),delivery_allowed=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--master-sha256',required=True)
    parser.add_argument('--list',required=True,type=Path,help='JSON array of view, path and optional receipt or source_sha256')
    parser.add_argument('--ffmpeg')
    opts=parser.parse_args()
    entries=json.loads(opts.list.read_text(encoding='utf-8-sig'))
    print(json.dumps(inventory(opts.master_sha256.lower(),entries,opts.ffmpeg),ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
