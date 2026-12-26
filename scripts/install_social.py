"""Install a trusted RedTraces v3 ZIP once, requiring an out-of-band SHA-256."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import tempfile
from zipfile import ZipFile


def install(archive, digest, root):
    target = root/"runtime/rt_social_v3"
    if target.exists():
        raise FileExistsError(target)
    backup = root/"backups"/digest.lower()/"rt_social_v3.zip"
    with archive.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest.lower():
            raise ValueError("Archive checksum mismatch")
    backup.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():
        with archive.open("rb") as src, backup.open("xb") as dest:
            shutil.copyfileobj(src,dest)
    with backup.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest() != digest.lower():
            raise ValueError("Backup checksum mismatch")
    required = {"config.json","tokenizer_config.json","tokenizer.json","model.safetensors","results.json"}
    with ZipFile(backup) as z, tempfile.TemporaryDirectory(dir=root) as staging:
        names = set(z.namelist())
        if not required <= names or len(names)!=len(z.namelist()) or sum(i.file_size for i in z.infolist()) > 700_000_000:
            raise ValueError("Unexpected contents")
        if z.testzip() is not None:
            raise ValueError("ZIP CRC failure")
        folder = Path(staging)/"model"
        folder.mkdir()
        for name in required:
            z.extract(name,folder)
            if name.endswith(".json"):
                json.loads((folder/name).read_text(encoding="utf8"))
        config = json.loads((folder/"config.json").read_text(encoding="utf8"))
        if config["id2label"] != {"0":"LOW_RELEVANCE","1":"RELEVANT"} or config["model_type"]!="roberta":
            raise ValueError("Incompatible checkpoint")
        with (folder/"model.safetensors").open("rb") as f:
            header_size = int.from_bytes(f.read(8),"little")
            if not 0 < header_size < 10**7:
                raise ValueError("Bad safetensors header")
            tensors = json.loads(f.read(header_size))
            if tensors["classifier.out_proj.weight"]["shape"] != [2,768]:
                raise ValueError("Missing binary classifier")
        target.parent.mkdir(exist_ok=True)
        folder.rename(target)
    print("Verified and installed", target, "backup",backup)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("sha256")
    args = cli.parse_args()
    install(args.archive,args.sha256,Path(__file__).resolve().parents[1]/"outputs/social-v2")
