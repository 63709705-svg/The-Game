from pathlib import Path
import json
import numpy as np
import soundfile as sf
from hashlib import sha256

folder=Path("MifaExpeditionArena/playtest_assets/feedback_audio")
summary=[]
for name in ("ui_levelup.ogg","comfx_lava_big.ogg"):
    file,=folder.rglob(name)
    pcm,rate=sf.read(file,dtype="float32",always_2d=True)
    ints,rate2=sf.read(file,dtype="int16",always_2d=True)
    assert rate==rate2
    active=np.where(np.any(ints!=0,axis=1))[0]
    record=dict(file=file.relative_to(folder).as_posix(),sha256=sha256(file.read_bytes()).hexdigest(),
                sample_rate=rate,frames=len(pcm),channels=pcm.shape[1],PCM16_B=ints.nbytes,
                initial_all_zero_pcm16_frames=int(active[0]),trailing_all_zero_pcm16_frames=int(len(ints)-active[-1]-1))
    if pcm.shape[1]==2:
        record.update(float_sample_equal=bool(np.array_equal(pcm[:,0],pcm[:,1])),
                      pcm16_unequal_frame_count=int(np.count_nonzero(ints[:,0]!=ints[:,1])))
    summary.append(record)
print(json.dumps(summary,ensure_ascii=False,indent=2))
