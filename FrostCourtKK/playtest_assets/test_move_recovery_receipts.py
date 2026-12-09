"""Sanity-check acceptance for a held key and for a release while refresh is blocked."""
import unittest

from verify_input_pair import Missing, recovery_motion


def trace(seat):
    rows = []
    def event(kind, **fields):
        row = {key:str(value) for key,value in fields.items()}
        rows.append(dict(row,event=kind,line=len(rows)+1))
    def positions(stage,tick,count,start,delta=0):
        for n in range(count):
            event("INPAIR_SAMPLE",player=seat,stage=stage,step=n+1,tick=tick+n,x=start+delta*n,y=500)
    event("INPAIR_KEY_READY",seat=seat,key="W",tick=0)
    event("INPUT",player=seat,mask=1,source="hardware",seq=10,tick=1)
    positions(f"hold_start_{seat}",1,8,0,10)
    event("INPAIR_HEARTBEAT_GATE",seat=seat,blocked=1,tick=9)
    event("INPUT_TIMEOUT",player=seat,seq=10,tick=33)
    positions(f"heartbeat_stopped_{seat}",34,10,310)
    if seat==1:
        event("INPAIR_HEARTBEAT_GATE",seat=seat,blocked=0,tick=44)
        event("INPUT_RECOVER",player=seat,seq=11,timeout_tick=33,tick=46)
        positions("held_after_recovery",47,14,320,10)
    event("INPAIR_KEY_RELEASE",seat=seat,key="W",tick=61)
    event("INPUT",player=seat,mask=0,source="hardware",seq=12,tick=62)
    if seat==2:
        event("INPAIR_HEARTBEAT_GATE",seat=seat,blocked=0,tick=63)
    positions(f"stable_release_{seat}",64,30,450 if seat==1 else 310)
    return rows


class RecoveryReceipts(unittest.TestCase):
    def test_physical_sequence(self):
        for seat in (1,2):
            self.assertEqual(recovery_motion(trace(seat),seat)["status"],"通过")

    def test_old_recovery_and_zero_travel(self):
        rows=trace(1)
        recovered=next(r for r in rows if r["event"]=="INPUT_RECOVER")
        recovered["timeout_tick"]="5"
        with self.assertRaises(Missing):
            recovery_motion(rows,1)
        recovered["timeout_tick"]="33"
        for r in rows:
            if r.get("stage")=="held_after_recovery":
                r["x"]="320"
        self.assertEqual(recovery_motion(rows,1)["status"],"异常")

    def test_release_then_stale_nonzero(self):
        rows=trace(2)
        rows.append(dict(event="INPUT",player="2",source="hardware",mask="1",seq="13",line=len(rows)+1,tick="95"))
        self.assertEqual(recovery_motion(rows,2)["status"],"异常")


if __name__=="__main__":
    unittest.main()
