import install as app,tempfile,io,contextlib
from pathlib import Path
def test(modern):
    model={'id':9,'name':app.name,'tabs':[],'dashcards':[]}
    counts={0:295451,1:281104,11:14347,21:281104,22:200200,23:80904,26:171}
    calls=[]
    def api(method,path,payload=None):
        if path.startswith('/search?'):return {'data':[]}
        if path=='/dashboard/2':
            assert method=='GET'
            return dict(name=app.title,dashcards=[{'card':{'dataset_query':{'stages':[]} if modern else {}}}])
        if path=='/database':return [dict(name='Medallion Vehicles',engine='postgres',id=2)]
        if path=='/dataset':
            if not modern and "stages" in payload:raise RuntimeError("HTTP 400")
            assert ('stages' in payload)==modern
            i=len(calls);calls.append(i)
            rows={18:[['Sep','2026-09-30','',1,5363],['Oct','','',31,257697],['Nov','','2026-11-03',3,18044]],24:[[1,281104],[2,200029],[3,200200]],25:[[1,115242],[3,115242]]}.get(i,[[counts.get(i,1)]])
            return dict(status='completed',data=dict(rows=rows))
        if path=='/dashboard':return model
        if path=='/card':
            return dict(id=next(sequence))
        assert path=='/dashboard/9'
        if method=='PUT':
            model.update(payload)
            for tab in model['tabs']:tab['id']=abs(tab['id'])
            for c in model['dashcards']:c['dashboard_tab_id']=abs(c['dashboard_tab_id'])
        return model
    sequence=iter(range(100,127))
    app.api=api
    with tempfile.TemporaryDirectory() as tmp:
        app.root=Path(tmp)
        counts[0]=0
        try:app.run()
        except RuntimeError as e:assert 'Counts' in str(e)
        else:raise AssertionError()
        assert not list(app.root.iterdir())
        calls.clear();counts[0]=295451
        app.run();app.run()
        assert len(calls)==27 and len(model['dashcards'])==31
        grid=set()
        for c in model['dashcards']:
            for x in range(c['col'],c['col']+c['size_x']):
                for y in range(c['row'],c['row']+c['size_y']):
                    k=c['dashboard_tab_id'],x,y
                    assert x<24 and k not in grid
                    grid.add(k)
with contextlib.redirect_stdout(io.StringIO()):
    test(True);test(False)
print('PASS simulated API, snapshot guard, protected source, repeat install, no overlap')
