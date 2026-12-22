"""Compare a non-Git installation to a pinned commit, without checkout or network."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from io import BytesIO


def classify(reference, local):
    if reference == local:
        return "same"
    if b'\0' not in reference + local:
        try:
            for data in (reference, local):
                data.decode('utf8')
            if reference.replace(b'\r\n', b'\n') == local.replace(b'\r\n', b'\n'):
                return 'line_endings'
        except UnicodeError:
            pass
    return "changed"


def compare(installed, clone, revision):
    if not re.fullmatch('[a-f0-9]{7,40}',revision):
        raise ValueError('Specify a commit ID')
    def git(*args):
        return subprocess.check_output(['git','-C',str(clone),*args])
    sha=git('rev-parse','--verify',revision+'^{commit}').decode('ascii').strip()
    listing=git('ls-tree','-rz','--name-only',sha).decode('utf8').split('\0')
    expected=set(listing)-{''}
    files={p.relative_to(installed).as_posix():p for p in installed.rglob('*')
           if '.git' not in p.relative_to(installed).parts and (p.is_file() or p.is_symlink())}
    result=dict(revision=sha,missing=sorted(expected-files.keys()),local_only=sorted(files.keys()-expected),
                changed=[],same=[],line_endings=[])
    # cat-file reads stored bytes even when worktree filters or export-ignore apply.
    shared=sorted(expected & files.keys())
    if any('\n' in name or '\r' in name for name in shared):
        raise ValueError('Unsupported path')
    payload=''.join(sha+':'+name+'\n' for name in shared).encode('utf8')
    stream=BytesIO(subprocess.check_output(['git','-C',str(clone),'cat-file','--batch'],input=payload))
    for name in shared:
        oid,kind,count=stream.readline().split()
        if kind!=b'blob':
            raise ValueError('Expected a file')
        original=stream.read(int(count))
        if stream.read(1)!=b'\n':
            raise ValueError('Truncated git response')
        path=files[name]
        kind='changed' if path.is_symlink() or not path.resolve().is_relative_to(installed.resolve()) else classify(original,path.read_bytes())
        result[kind].append(name)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('installed',type=Path)
    parser.add_argument('clone',type=Path)
    parser.add_argument('revision')
    args=parser.parse_args()
    print(json.dumps(compare(**vars(args)),indent=2))
