"""Local Metabase dashboard installer, Python standard library only."""
import json, sys, getpass, uuid
from pathlib import Path
from urllib import request, error
from datetime import datetime
from copy import deepcopy

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self,*args): return None
client=request.build_opener(request.ProxyHandler({}), NoRedirect())
headers={'Content-Type':'application/json'}
root=Path('/private')
def api(method,path,payload=None):
    req=request.Request('http://127.0.0.1:3000/api'+path,
        data=None if payload is None else json.dumps(payload).encode(),
        headers=headers,method=method)
    try:
        with client.open(req,timeout=180) as r:
            raw=r.read()
            return json.loads(raw) if raw.strip() else {}
    except error.HTTPError as e:
        detail=e.read().decode(errors='replace')[:450] if path!='/session' else 'Check Metabase login.'
        raise RuntimeError('%s %s HTTP %s %s'%(method,path,e.code,detail)) from None

def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def query(db,sql,modern):
    if modern:
        return {'database':db,'lib/type':'mbql/query','stages':[{'lib/type':'mbql.stage/native','lib/uuid':str(uuid.uuid4()),'native':sql,'template-tags':{}}]}
    return {'database':db,'type':'native','native':{'query':sql,'template-tags':{}}}
def save(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
name='Craigslist | Pasar kendaraan bekas AS · V4.2'
tabs=['Ringkasan','Kualitas data','Analisis pasar','Analisis VIN']
notes=[
'**Craigslist AS · 30 Sep–3 Nov 2026 (UTC)**  \nSatu iklan dihitung per ID. Harga penawaran dan odometer memakai iklan yang lolos pemeriksaan harga, tahun model, dan odometer. Satu kendaraan bisa diiklankan berulang.',
'**Apa arti lolos validasi?**  \nHarga di atas 0 dan di bawah USD 1 juta, odometer 0 hingga kurang dari 1 juta, tahun model 1886 hingga tahun berjalan + 1. VIN boleh kosong. Satu iklan bisa gagal di beberapa kolom.',
'**Bandingkan minggu dengan cakupan yang sama**  \nSeptember dan November hanya sebagian bulan. Grafik memakai pekan Senin–Minggu di dalam rentang data dengan iklan di ketujuh hari UTC. Semua angka di tab ini memakai iklan lolos validasi.',
'**VIN adalah nomor identifikasi kendaraan.**  \nUntuk setiap VIN terisi, metode C memilih iklan valid terbaru. Semua iklan valid tanpa VIN tetap dihitung, sehingga jumlah terpilih tidak menunjukkan jumlah kendaraan unik.']
spec=[]
def add(tab,x,y,w,h,label,sql,display='table',settings=None):
    settings=dict(settings or {})
    idx=len(spec)
    if idx in (2,12):
        settings.update({'scalar.suffix':'%','scalar.decimals':2})
        label=label.replace(' (%)','')
    if idx in (3,4):settings.update({'scalar.prefix':'$','scalar.decimals':2})
    if idx==9: settings['graph.x_axis.scale']='ordinal'
    if idx in (7,15,20):settings['table.column_widths']={7:[112,94,85],15:[100,103,65,102,92,95,145],20:[80,110,80]}[idx]
    spec.append((tab,x,y,w,h,label,sql,display,settings or {}))
def plot(dim,metric,color='#1976A3'):
    return {'graph.dimensions':[dim],'graph.metrics':[metric],'graph.colors':[color],
            'graph.show_values':False,'graph.x_axis.title_text':dim,'graph.y_axis.title_text':metric}
def kpi(tab,i,label,expr,source='vehicle_kpi',y=3):
    add(tab,i*8,y,8,4,label,'SELECT '+expr+' AS "Nilai" FROM mart.vw_'+source,'scalar',{'scalar.compact':False})
for i,(label,col) in enumerate([
('Seluruh iklan','total_listings'),('Lolos tiga pemeriksaan','clean_listings'),('Persentase lolos (%)','clean_listing_pct'),
('Median harga (USD)','median_clean_price'),('Rata-rata harga (USD)','avg_clean_price'),('Odometer rata-rata · satuan belum dikonfirmasi','avg_clean_odometer')]):
    kpi(0,i%3,label,col,y=3+4*(i//3))
detail='mart.vw_vehicle_listing_detail'
brand="lower(trim(manufacturer)) NOT IN ('','unknown')"
add(0,0,11,12,8,'10 merek dengan iklan terbanyak · semua ID',f'''SELECT upper(trim(manufacturer)) AS "Merek", count(*) AS "Iklan" FROM {detail} WHERE {brand} GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 10''','row',plot('Merek','Iklan'))
add(0,12,11,12,8,'Harga rata-rata tertinggi · minimal 100 iklan valid',f'''SELECT upper(trim(manufacturer)) AS "Merek", round(avg(price),2) AS "USD",count(*) AS "Iklan valid" FROM {detail} WHERE is_clean_listing AND {brand} GROUP BY 1 HAVING count(*)>=100 ORDER BY 2 DESC,1 LIMIT 10''')
add(0,0,19,12,8,'Jumlah iklan per wilayah AS · semua ID',"""SELECT upper(state) AS "Wilayah",sum(total_listings) AS "Iklan" FROM mart.vw_vehicle_by_state WHERE state ~ '^[A-Za-z]{2}$' GROUP BY 1""",'map',{'map.type':'region','map.region':'us_states','map.dimension':'Wilayah','map.metric':'Iklan'})
add(0,12,19,12,8,'Harga rata-rata · minimal 100 iklan valid per tahun','''SELECT model_year::text AS "Tahun model",avg_clean_price AS "USD" FROM mart.vw_vehicle_by_year WHERE model_year BETWEEN 2000 AND 2026 AND clean_listings>=100 ORDER BY model_year''','line',plot('Tahun model','USD'))
for i,(label,col) in enumerate([('Seluruh iklan','total_listings'),('Gagal minimal satu pemeriksaan','non_clean_listings'),('Persentase gagal (%)','100-clean_listing_pct')]): kpi(1,i,label,col)
issues=f""" FROM {detail} CROSS JOIN LATERAL (VALUES ('Harga',is_valid_price),('Tahun model',is_valid_year),('Odometer',is_valid_odometer)) AS attr(field_name,ok) """
add(1,0,7,11,6,'Iklan gagal per kolom · bisa tumpang tindih','SELECT field_name AS "Kolom",count(*) AS "Iklan"'+issues+'WHERE NOT ok GROUP BY 1 ORDER BY 2 DESC','row',plot('Kolom','Iklan','#BE593C'))
add(1,11,7,13,6,'Hasil pemeriksaan per kolom','''SELECT field_name AS "Kolom",count(*) FILTER(WHERE ok) AS "Lolos",count(*) FILTER(WHERE NOT ok) AS "Gagal",round(100.0*count(*) FILTER(WHERE NOT ok)/count(*),2) AS "Gagal (%)"'''+issues+'GROUP BY 1 ORDER BY 3 DESC')
add(1,0,13,24,8,'Contoh 100 iklan bermasalah · urut ID terbesar',f"""SELECT listing_id::text AS "ID iklan",upper(coalesce(manufacturer,'—')) AS "Merek",state AS "Wilayah",price AS "Harga (USD)",model_year::text AS "Tahun",odometer AS "Odometer",concat_ws(', ',CASE WHEN NOT is_valid_price THEN 'Harga' END,CASE WHEN NOT is_valid_year THEN 'Tahun' END,CASE WHEN NOT is_valid_odometer THEN 'Odometer' END) AS "Kolom gagal" FROM {detail} d WHERE NOT is_clean_listing ORDER BY d.listing_id DESC LIMIT 100""")
week=f"""WITH src AS (SELECT (posting_date AT TIME ZONE 'UTC')::date AS dt,price FROM {detail} WHERE is_clean_listing),
w AS (SELECT date_trunc('week',dt::timestamp)::date AS monday,count(*) AS n,percentile_cont(0.5) WITHIN GROUP(ORDER BY price) AS med FROM src GROUP BY 1 HAVING count(DISTINCT dt)=7)
SELECT to_char(monday,'DD Mon')||' - '||to_char(monday+6,'DD Mon') AS "Pekan", """
for i,(label,metric,val) in enumerate([('Median harga penawaran mingguan (USD)','USD','med'),('Volume iklan mingguan','Iklan','n')]):
    add(2,12*i,3,12,7,label,week+val+' AS "'+metric+'" FROM w WHERE monday>(SELECT min(dt) FROM src) AND monday+6<(SELECT max(dt) FROM src) ORDER BY monday','bar',dict(plot('Pekan',metric,['#1976A3','#008879'][i]),**{'graph.show_values':True,'graph.y_axis.auto_range':True}))
add(2,0,10,24,5,'Cakupan bulanan · tanggal pertama dan terakhir yang teramati (UTC)',f"""SELECT to_char(dt,'YYYY-MM') AS "Bulan",min(dt)::text AS "Awal",max(dt)::text AS "Akhir",count(DISTINCT dt) AS "Hari aktif",count(*) AS "Iklan",percentile_cont(0.5) WITHIN GROUP(ORDER BY price) AS "Median (USD)" FROM (SELECT (posting_date AT TIME ZONE 'UTC')::date AS dt,price FROM {detail} WHERE is_clean_listing) s GROUP BY 1 ORDER BY 1""")
add(2,0,15,13,8,'Median harga menurut usia saat diiklankan · 0–20 tahun','SELECT age_years AS "Tahun iklan dikurangi tahun model", median_usd AS "USD" FROM mart.vw_price_age WHERE age_years BETWEEN 0 AND 20 ORDER BY 1','line',plot('Tahun iklan dikurangi tahun model','USD'))
add(2,13,15,11,8,'Merek dengan iklan terbanyak per wilayah','SELECT state AS "Wilayah", upper(brand) AS "Merek",listings AS "Iklan" FROM mart.vw_state_brand WHERE brand_rank=1 ORDER BY 3 DESC,1,2')
for i,(label,col) in enumerate([('A · Semua iklan valid','clean_listings'),('C · Setelah seleksi VIN','selected_listings'),('Iklan tersisih (A − C)','extra_clean_listings')]): kpi(3,i,label,col,'vin_quality')
add(3,0,7,24,5,'Dampak urutan seleksi pada harga penawaran',"""SELECT CASE left(method,1) WHEN '1' THEN 'A · Semua iklan valid' WHEN '2' THEN 'B · Pilih terbaru, lalu validasi' ELSE 'C · Validasi, lalu pilih terbaru' END AS "Metode", listings AS "Iklan",with_vin AS "Ada VIN",missing_vin AS "Tanpa VIN",avg_usd AS "Rata-rata (USD)",median_usd AS "Median (USD)" FROM mart.vw_vin_comparison ORDER BY method""")
add(3,0,12,16,5,'VIN kosong · jumlah sama, penyebut berbeda',"""SELECT CASE left(method,1) WHEN '1' THEN 'A · Sebelum' ELSE 'C · Sesudah' END AS "Seleksi",missing_vin AS "Tanpa VIN",listings AS "Total iklan",round(100.0*missing_vin/nullif(listings,0),2) AS "Tanpa VIN (%)" FROM mart.vw_vin_comparison WHERE left(method,1) IN ('1','3') ORDER BY method""")
kpi(3,2,'VIN tambahan yang terwakili (C − B)','recovered_groups','vin_quality',12)
def make_layout(ids):
    cards=[]
    def place(j,x,y,w,h,cid,settings):
        cards.append(dict(id=-1-len(cards),card_id=cid,dashboard_tab_id=-100-j,row=y,col=x,size_x=w,size_y=h,series=[],parameter_mappings=[],visualization_settings=settings))
    for j,n in enumerate(notes):
        place(j,0,0,24,3,None,{'virtual_card':{'name':None,'display':'text','dataset_query':{},'archived':False},'text':n})
    for i,s in enumerate(spec):
        place(*s[:5],ids[i],{})
    return {'tabs':[dict(id=-100-i,name=t) for i,t in enumerate(tabs)],'dashcards':cards}
def verify(d,ids):
    names={t['id']:t['name'] for t in d['tabs']}
    need(set(names.values())==set(tabs),'Check tabs in demo dashboard.')
    for c in make_layout(ids)['dashcards']:
        need(any(names.get(a.get('dashboard_tab_id'))==tabs[-100-c['dashboard_tab_id']] and a.get('card_id')==c['card_id'] and (c['card_id'] or a.get('visualization_settings',{}).get('text')==c['visualization_settings']['text']) for a in d['dashcards']),'Review demo card placement.')
def run(*_):
    src={'collection_id':None}
    listing=api('GET','/database')
    dbs=[b['id'] for b in (listing if isinstance(listing,list) else listing['data']) if b['name'].strip()=='Medallion Vehicles' and b['engine']=='postgres']
    need(len(dbs)==1,'Check Medallion Vehicles connection.')
    db=dbs[0];modern=True
    out=root/'dashboard.json'
    state=json.loads(out.read_text()) if out.exists() else {'cards':[]}
    if state.get('id'):
        demo=api('GET','/dashboard/'+str(state['id']))
        need(demo['name']==name,'Unexpected destination.')
        if demo.get('dashcards'):
            verify(demo,state['cards']);print('Already installed.');return
    queries=[];values=[]
    for i,s in enumerate(spec):
        print(i+1,'/',len(spec),s[5],flush=True)
        q=query(db,s[6],modern)
        try:r=api('POST','/dataset',q)
        except RuntimeError as e:
            if i or 'HTTP 400' not in str(e):raise
            modern=not modern;q=query(db,s[6],modern);r=api('POST','/dataset',q)
        rows=r.get('data',{}).get('rows')
        need(r.get('status')=='completed' and rows,'Query failed or empty: '+s[5]+' '+str(r.get('error',''))[:200])
        queries.append(q);values.append(rows)
    # Create only on the documented demo snapshot.
    matches=api('GET','/search?q=Craigslist')
    if not state.get('id'):
        need(not any(x.get('name')==name for x in matches['data']),'Existing V4.2 found. Open it or restore dashboard/private/dashboard.json.')
    need([int(values[i][0][0]) for i in [0,1,11,21,22,23,26]]==[295451,281104,14347,281104,200200,80904,171],'Counts changed. Review snapshot before presenting.')
    need(len(values[18])==3 and sum(int(row[4]) for row in values[18])==281104 and values[18][0][1]=='2026-09-30' and values[18][-1][2]=='2026-11-03','Unexpected coverage. Check monthly data.')
    need([int(row[1]) for row in values[24]]==[281104,200029,200200] and [int(row[1]) for row in values[25]]==[115242,115242],'VIN reconciliation failed.')
    need([r[0] for r in values[16]]==[r[0] for r in values[17]],'Week mismatch')
    print('Weekly comparison:',values[17])
    if not state.get('id'):
        state['id']=api('POST','/dashboard',dict(name=name,collection_id=src.get('collection_id'),description='Analisis harga penawaran Craigslist · sumber Kaggle · 30 Sep–3 Nov 2026 UTC.'))['id']
        save(out,state)
    dest='/dashboard/'+str(state['id'])

    for i,s in enumerate(spec):
        if i<len(state['cards']):continue
        obj=api('POST','/card',dict(name=s[5],description='V4.2 · '+tabs[s[0]],collection_id=src.get('collection_id'),dataset_query=queries[i],display=s[7],visualization_settings=s[8]))
        state['cards'].append(obj['id']);save(out,state)
    demo=api('GET',dest)
    need(demo['name']==name and not demo.get('dashcards') and not demo.get('tabs'),'Destination already edited.')
    api('PUT',dest,make_layout(state['cards']))
    verify(api('GET',dest),state['cards'])
    print('PASS V4.2 | 27 queries, 4 tabs, 4 notes. Existing dashboards unchanged.')
def main():
    username=input('Metabase email: ').strip()
    password=getpass.getpass('Metabase password: ')
    token=api('POST','/session',dict(username=username,password=password))['id']
    headers['X-Metabase-Session']=token
    try:run('restore' in sys.argv)
    finally:
        try:api('DELETE','/session')
        except Exception:pass
if __name__=='__main__':
    try:main()
    except Exception as e:
        print('STOP:',e);sys.exit(1)
