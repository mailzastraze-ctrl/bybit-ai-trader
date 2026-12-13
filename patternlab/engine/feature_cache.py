"""Immutable feature arrays, versioned and memory-mapped; atomic manifest commit."""
import json, os, uuid, hashlib
from pathlib import Path
import numpy as np
from search_config import FEATURE_SCHEMA

def load_features(folder,digest,train,a,aux,build,log):
    folder=Path(folder)/'feature_cache';folder.mkdir(exist_ok=True)
    key=hashlib.sha256(f'{digest}:{train}:{FEATURE_SCHEMA}'.encode()).hexdigest()[:24]
    meta=folder/(key+'.json')
    def read():
        m=json.loads(meta.read_text(encoding='utf-8'))
        names=m['names']; X,Q,atr=[np.load(folder/m[k],mmap_mode='r',allow_pickle=False) for k in ('X','Q','atr')]
        if X.shape!=(len(names),len(a)) or Q.shape!=(len(names),12) or atr.shape!=(len(a),) or any(z.dtype!=np.float64 or not z.flags.c_contiguous for z in (X,Q,atr)):raise ValueError('invalid cache layout')
        return names,X,Q,atr
    try:
        result=read();log('Feature cache: hit / mmap');return result
    except (OSError,ValueError,KeyError,TypeError,EOFError):pass
    names,X,Q,atr=build(a,train,aux);token=key+'-'+uuid.uuid4().hex
    m={'names':names}; written=[]
    try:
        for k,z in zip(('X','Q','atr'),(X,Q,atr)):
            filename=token+'-'+k+'.npy';np.save(folder/filename,np.ascontiguousarray(z),allow_pickle=False);written.append(folder/filename);m[k]=filename
        tmp=folder/(token+'.json');tmp.write_text(json.dumps(m),encoding='utf-8');os.replace(tmp,meta)
        log('Feature cache: built / mmap');return read()
    except OSError as e:
        log(f'Feature cache unavailable: {e}');return names,X,Q,atr
