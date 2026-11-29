"""Image seed: only reviewed template config; never copy runtime data from a PC."""
from pathlib import Path
import shutil

root=Path(__file__).resolve().parents[1]
for relative in ('data/config.json','data/persona-profiles/linmuwan.json','data/media-catalog-linmuwan.json','upstream-v1.2.0/data/config.json'):
    source=root/'templates'/relative
    if source.is_file():
        target=root/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
