"""Optional source-only diagnostic patch for llama.cpp engines with MCT1 support.

Dry run by default. Does not install, build or replace an executable.
"""
import argparse
from pathlib import Path

HEADER='write_trace_header(split_sum);'
RECORD='fwrite(ids.data(), sizeof(int32_t), ids.size(), trace);'
MARKER='// Inference Workbench live trace flush'

def patched(source):
    if MARKER in source: raise ValueError('Trace flush patch is already present.')
    if 'LLAMA_MOE_CACHE_TRACE' not in source or 'MCT1' not in source:
        raise ValueError('This source does not contain the known native MCT1 trace implementation.')
    if source.count(HEADER)!=1 or source.count(RECORD)!=1:
        raise ValueError('Source layout differs from the supported implementation. No changes made.')
    return source.replace(HEADER,HEADER+'\n            fflush(trace); '+MARKER,1).replace(
        RECORD,RECORD+'\n        fflush(trace); '+MARKER,1)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source_root',type=Path,help='Existing llama.cpp source checkout')
    parser.add_argument('--apply',action='store_true',help='Write patch and create a backup of this single C++ file')
    args=parser.parse_args()
    p=args.source_root/'src'/'llama-moe-cache.cpp'
    try:
        original=p.read_bytes()
        raw=original.decode('utf-8')
        modified=patched(raw)
        if not args.apply:
            print('Compatible trace writer found. No files changed. Add --apply to patch source for diagnostic rebuild.')
            return
        backup=p.with_name(p.name+'.workbench-backup')
        # Exclusive creation so previous user edits/backups cannot be overwritten.
        with backup.open('xb') as f: f.write(original)
        temp=p.with_name(p.name+'.workbench-tmp')
        with temp.open('xb') as f: f.write(modified.encode('utf-8'))
        temp.replace(p)
        print('Patched trace flush. Backup:',backup)
        print('Rebuild your existing source using its original build options. This is diagnostic only; it may slow inference.')
    except (OSError,ValueError) as e: parser.exit(1,str(e)+'\n')

if __name__=='__main__': main()
