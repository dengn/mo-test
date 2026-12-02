"""Keep native builds reproducible while reclaiming workspace blocks between measurements."""
from datetime import datetime, timezone
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

BASE=Path(__file__).resolve().parents[1]

def checksum(file):
    with file.open('rb') as reader:
        return hashlib.file_digest(reader,'sha256').hexdigest()

def bundled_libraries(executable):
    libraries={}
    listing=subprocess.check_output(['ldd',executable],text=True)
    for line in listing.splitlines():
        if '=>' not in line:continue
        name,location=line.split('=>',1)
        value=location.strip().split()[0]
        if value=='not':raise RuntimeError(line)
        path=Path(value)
        if path.is_absolute() and path.resolve().is_relative_to(executable.parent.resolve()):
            filename=path.resolve()
            libraries[name.strip()]=dict(path=str(filename.relative_to(executable.parent.resolve())),sha256=checksum(filename))
    return libraries

def archived(stage):
    meta=json.loads((stage/'results/main-version.json').read_text())
    exe=Path(meta['binary'])
    storage=stage/'results/retired-native-archive.json'
    rec=json.loads(storage.read_text())
    blob=exe.with_name('mo-service.gz')
    if (rec['commit']!=meta['commit'] or rec['original_sha256']!=meta['binary_sha256'] or
        blob.stat().st_size!=rec['archive_bytes'] or checksum(blob)!=rec['archive_sha256']):
        raise ValueError(f'Invalid archived native build in {stage}')
    return blob,rec

def compact(stage):
    meta=json.loads((stage/'results/main-version.json').read_text())
    if stage==(BASE/'current-batch').resolve() or not (Path(meta['data_directory'])/'mo-data.tar.gz').is_file():return 0
    if stage!=BASE and stage.name!='batch-'+meta['commit'][:8]:raise ValueError(stage)
    exe=Path(meta['binary'])
    if exe.parent.resolve()!=(stage/'sources/matrixone-main').resolve():raise ValueError(exe)
    if not exe.is_file():return 0
    if exe.is_symlink() or exe.stat().st_nlink!=1:return 0
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if os.readlink(proc/'exe')==str(exe) or (proc/'cmdline').read_bytes().split(b'\0')[0]==os.fsencode(exe):return 0
        except (FileNotFoundError,PermissionError,ProcessLookupError):continue
    first=exe.stat()
    digest=checksum(exe)
    if digest!=meta['binary_sha256']:raise ValueError(f'ELF changed in {stage}')
    libs=bundled_libraries(exe)
    blob=exe.with_name('mo-service.gz')
    if blob.exists():return 0
    with tempfile.NamedTemporaryFile(dir=exe.parent,delete=False) as tmp:
        temp=Path(tmp.name)
    try:
        with exe.open('rb') as original,gzip.open(temp,'wb',compresslevel=2) as compressed:
            shutil.copyfileobj(original,compressed,length=1<<20)
        with gzip.open(temp,'rb') as restored:
            if hashlib.file_digest(restored,'sha256').hexdigest()!=digest:raise IOError('ELF archive verification failed')
        last=exe.stat()
        if (last.st_ino,last.st_size,last.st_mtime_ns)!=(first.st_ino,first.st_size,first.st_mtime_ns):raise IOError('retired ELF changed')
        receipt=dict(commit=meta['commit'],original=str(exe),mode=first.st_mode&0o777,original_bytes=first.st_size,
                     original_sha256=digest,archive_bytes=temp.stat().st_size,archive_sha256=checksum(temp),
                     libraries=libs,verified_at=datetime.now(timezone.utc).isoformat(),
                     restore=['python3',str(BASE/'bench/retired_native.py'),'restore',str(stage)])
        temp.replace(blob)
        target=stage/'results/retired-native-archive.json'
        part=target.with_suffix('.part')
        part.write_text(json.dumps(receipt,indent=2))
        part.replace(target)
        exe.unlink()
        return first.st_size-blob.stat().st_size
    finally:temp.unlink(missing_ok=True)

def archive_link_inputs(stage):
    meta=json.loads((stage/'results/main-version.json').read_text())
    tree=Path(meta['binary']).parent
    if stage==(BASE/'current-batch').resolve() or not (Path(meta['data_directory'])/'mo-data.tar.gz').is_file():return 0
    if not (stage/'results/retired-native-archive.json').is_file():return 0
    dest=stage/'results/retired-link-inputs.zip'
    if dest.exists():return 0
    files={p.relative_to(tree).as_posix():p for pattern in ('lib/*.a','cgo/*.a','cgo/*.o','thirdparties/install/lib/*.a')
           for p in tree.glob(pattern) if p.is_file() and not p.is_symlink() and p.stat().st_nlink==1}
    tracked=subprocess.check_output(['git','-C',tree,'ls-files','-z','--',*files]).decode().split(chr(0)) if files else []
    files={k:p for k,p in files.items() if k not in tracked}
    if not files:return 0
    part=dest.with_suffix('.part')
    entries={};members=set()
    with zipfile.ZipFile(part,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        for rel,path in files.items():
            before=path.stat()
            digest=checksum(path)
            entries[rel]=dict(sha256=digest,bytes=before.st_size,mode=before.st_mode&0o777,
                              mtime_ns=before.st_mtime_ns,ino=before.st_ino)
            if digest not in members:z.write(path,'blobs/'+digest);members.add(digest)
        z.writestr('members.json',json.dumps(entries,indent=2))
    with zipfile.ZipFile(part) as z:
        if json.loads(z.read('members.json'))!=entries:raise IOError(part)
        for digest in members:
            with z.open('blobs/'+digest) as f:
                if hashlib.file_digest(f,'sha256').hexdigest()!=digest:raise IOError(part)
    for rel,path in files.items():
        st=path.stat();rec=entries[rel]
        if (st.st_ino,st.st_size,st.st_mtime_ns)!=(rec['ino'],rec['bytes'],rec['mtime_ns']):raise IOError(path)
    part.replace(dest)
    receipt=dict(commit=meta['commit'],archive=dest.name,sha256=checksum(dest),files=len(files),unique_blobs=len(members),
                 bytes_before=sum(r['bytes'] for r in entries.values()),archive_bytes=dest.stat().st_size,
                 restore=['python3',str(BASE/'bench/retired_native.py'),'restore-links',str(stage)])
    temp=dest.with_suffix('.json.part')
    temp.write_text(json.dumps(receipt,indent=2));temp.replace(dest.with_suffix('.json'))
    for path in files.values():path.unlink()
    return receipt['bytes_before']-receipt['archive_bytes']

def restore_links(stage):
    info=json.loads((stage/'results/retired-link-inputs.json').read_text())
    meta=json.loads((stage/'results/main-version.json').read_text())
    archive=stage/'results/retired-link-inputs.zip'
    if info['commit']!=meta['commit'] or info['sha256']!=checksum(archive):raise ValueError(archive)
    tree=Path(meta['binary']).parent
    with zipfile.ZipFile(archive) as z:
        for rel,saved in json.loads(z.read('members.json')).items():
            path=tree/rel
            if not path.resolve().is_relative_to(tree.resolve()):raise ValueError(path)
            if path.exists():
                if checksum(path)!=saved['sha256']:raise ValueError(path)
                continue
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f,z.open('blobs/'+saved['sha256']) as blob:
                tmp=Path(f.name);shutil.copyfileobj(blob,f,length=1<<20)
            try:
                if checksum(tmp)!=saved['sha256']:raise ValueError(tmp)
                tmp.chmod(saved['mode']);os.utime(tmp,ns=(saved['mtime_ns'],saved['mtime_ns']))
                os.link(tmp,path)
            finally:tmp.unlink(missing_ok=True)

def restore(stage):
    blob,info=archived(stage)
    exe=Path(info['original'])
    if exe.exists():
        if checksum(exe)!=info['original_sha256']:raise ValueError(exe)
        return
    with tempfile.NamedTemporaryFile(dir=exe.parent,delete=False) as file:
        tmp=Path(file.name)
        with gzip.open(blob,'rb') as restored:shutil.copyfileobj(restored,file,length=1<<20)
    try:
        if checksum(tmp)!=info['original_sha256']:raise ValueError(blob)
        tmp.chmod(info['mode'])
        os.link(tmp,exe)
    finally:tmp.unlink(missing_ok=True)

def main():
    command=sys.argv[1]
    with (BASE/'results/.retired-native.lock').open('a') as gate:
        fcntl.flock(gate,fcntl.LOCK_EX)
        if command=='restore':
            restore(Path(sys.argv[2]).resolve())
        elif command=='restore-links':
            restore_links(Path(sys.argv[2]).resolve())
        elif command=='maintain':
            for stage in [BASE,*sorted(BASE.glob('batch-*'))]:
                if shutil.disk_usage(BASE).free>=18*(1<<30):break
                if (stage/'results/main-version.json').is_file():
                    released=compact(stage)
                    if released:print(stage.name,'ELF',released,flush=True)
                    if shutil.disk_usage(BASE).free<18*(1<<30):
                        freed=archive_link_inputs(stage)
                        if freed:print(stage.name,'static link inputs',freed,flush=True)
        else:raise ValueError(command)
if __name__=='__main__':main()
