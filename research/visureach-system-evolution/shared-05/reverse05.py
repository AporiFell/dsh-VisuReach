"""Serial multi-core cross-check with the candidate both first and last."""
from compare05 import inputs, run, json

if __name__=='__main__':
    rows=inputs()
    for name in ('LVB01','MME05','MLVU01'):
        expected=None
        for mode in ('05','04','rc4','rc4','04','05'):
            result = run(rows[name]['VisuReach rc.4'],mode)
            print(json.dumps(result,separators=(',',':')),flush=True)
            if name=='MLVU01' and mode=='04':
                assert not result['ok'] and result['failed']=='video_open'
                continue
            assert result['ok']
            if expected is not None:
                assert result['images']==expected
            expected=result['images']
