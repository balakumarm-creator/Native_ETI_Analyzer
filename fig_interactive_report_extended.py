"""Offline ETI FIG explorer. Python 3.10+, no third-party dependencies for CLI.
Extended FIGs are preserved byte-for-byte and annotated conservatively.
"""
import argparse
from collections import Counter
import html
import json
from pathlib import Path
from native_eti_analyzer import frames, parse_frame, crc_ccitt
from service_mapping import map_services
from fig_extended_decoder import decode
from fig21_frequency import decode_fig21

TARGET={6:'Service linking',13:'User applications',18:'Announcement support',19:'Announcement switching',21:'Frequency information'}

def collect(path, limit=0):
    counts=Counter(); samples={}; bad=0; good=0; frame_count=0
    for frame_idx, raw in frames(path,limit):
        frame_count+=1
        f=parse_frame(raw)
        for fib_idx in range(0,len(f['fic']),32):
            fib=f['fic'][fib_idx:fib_idx+32]
            if len(fib)!=32: continue
            if (crc_ccitt(fib[:30]) ^ 0xffff)!=int.from_bytes(fib[30:32],'big'):
                bad+=1;continue
            good+=1; p=0
            while p<30:
                header=fib[p]
                if header==255:break
                typ=header>>5; length=header&31
                if not length or p+1+length>30:break
                payload=fib[p+1:p+1+length];p+=length+1
                if typ!=0 or not payload:continue
                ext=payload[0]&31
                if ext not in TARGET:continue
                pd=(payload[0]>>5)&1; oe=(payload[0]>>6)&1; cn=(payload[0]>>7)&1
                key=(ext,pd,oe,cn,payload.hex())
                counts[key]+=1
                if key not in samples:
                    samples[key]={'fig':f'0/{ext}','extension':ext,'name':TARGET[ext],
                        'pd':pd,'oe':oe,'cn':cn,'payload_hex':payload.hex(' ').upper(),
                        'body_hex':payload[1:].hex(' ').upper(),
                        'decoded_fields':({'frequency_information':decode_fig21(payload)} if ext==21 else decode(ext,payload)),
                        'first_frame':frame_idx,'first_seconds':round(frame_idx*.024,3),
                        'fib_index':fib_idx//32,
                        'interpretation':'Raw FIG payload retained; extension-specific subfields not asserted'}
    records=[]
    for k,v in samples.items():
        v['occurrences']=counts[k];records.append(v)
    records.sort(key=lambda r:(r['extension'],r['first_frame']))
    return {'file':Path(path).name,'frames':frame_count,'valid_fibs':good,'invalid_fibs':bad,
            'records':records,'fig_occurrences':dict(sorted(Counter({f'0/{ext}':sum(n for k,n in counts.items() if k[0]==ext) for ext in TARGET}).items()))}

def generate(path, out, limit=0):
    data=collect(path,limit)
    mapping=map_services(path,limit)
    data['ensemble_id']=mapping.get('ensemble_id')
    data['services']=mapping.get('rows',[])
    payload=json.dumps(data,ensure_ascii=False).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    page='''<!doctype html><html lang="en"><meta charset="utf-8"><title>ETI FIG Interactive Report</title>
<style>body{font:15px system-ui,Segoe UI,sans-serif;background:#f4f7fb;color:#18243b;margin:0}header{background:#133c66;color:white;padding:22px 5%}main{margin:24px auto;max-width:1450px;padding:0 20px}.cards{display:flex;flex-wrap:wrap;gap:12px}.card{background:white;border-radius:9px;padding:16px;box-shadow:0 2px 8px #ccd5e4;min-width:140px}section{background:white;border-radius:9px;padding:20px;margin-top:20px;overflow:auto}table{border-collapse:collapse;width:100%}th,td{border-bottom:1px solid #e4eaf1;padding:9px;text-align:left;vertical-align:top}th{background:#eaf1f9;position:sticky;top:0}input,select{padding:8px;border:1px solid #aabbd0;border-radius:5px;margin:5px}code{font-size:12px;word-break:break-all}small{color:#52637b}button{cursor:pointer}</style>
<header><h1>ETI Ensemble &amp; FIG Explorer</h1><div id="source"></div></header><main><div id="cards" class="cards"></div>
<section><h2>Services and subchannels</h2><input id="svcSearch" placeholder="Filter service / ID" oninput="renderServices()"><table><thead><tr><th>Ensemble</th><th>Service</th><th>Service ID</th><th>SubChId</th><th>ETI position</th><th>Bitrate kbps</th></tr></thead><tbody id="services"></tbody></table></section>
<section><h2>Extended FIG 0 data</h2><p>FIG 0/6 linking, 0/13 user applications, 0/18 announcement support, 0/19 announcement switching, 0/21 frequency information. The raw FIG bytes are preserved for standards-based inspection. Counts include repeated transmissions.</p><select id="fig" onchange="renderFigs()"><option value="">All FIGs</option><option>0/6</option><option>0/13</option><option>0/18</option><option>0/19</option><option>0/21</option></select><input id="figSearch" placeholder="Search raw hex / name" oninput="renderFigs()"><table><thead><tr><th>FIG</th><th>Purpose</th><th>Occurrences</th><th>First seen (s)</th><th>PD/OE/CN</th><th>Decoded fields</th><th>Raw payload (hex)</th></tr></thead><tbody id="figRows"></tbody></table></section>
<section><h2>Interpretation &amp; limitations</h2><p>FIB CRC validation precedes FIG collection. This report identifies extension headers and flags, and provides raw payloads, and partially interprets FIG 0/13 user applications and FIG 0/18 announcement clusters. FIG 0/6 linking sets, FIG 0/19 switching and FIG 0/21 frequency records are <strong>not fully decoded</strong>; ambiguous subfields remain raw. An observed FIG is not proof that a service uses a particular feature. Elapsed time assumes 24 ms per ETI frame. DLS/DL+/SLS are outside this FIG-only report.</p></section></main>
<script>const d=DATA;
function td(v){const e=document.createElement('td');e.textContent=v??'';return e}
function addRow(body,values){const tr=document.createElement('tr');values.forEach(v=>tr.appendChild(td(v)));body.appendChild(tr)}
function renderServices(){const b=document.getElementById('services');b.replaceChildren();const q=document.getElementById('svcSearch').value.toLowerCase();d.services.filter(r=>JSON.stringify(r).toLowerCase().includes(q)).forEach(r=>addRow(b,[d.ensemble_id,r.label,r.service_id,r.subchannel_id,r.eti_position,r.bitrate_kbps]))}
function renderFigs(){const b=document.getElementById('figRows');b.replaceChildren();const fig=document.getElementById('fig').value,q=document.getElementById('figSearch').value.toLowerCase();d.records.filter(r=>(!fig||r.fig===fig)&&JSON.stringify(r).toLowerCase().includes(q)).forEach(r=>addRow(b,[r.fig,r.name,r.occurrences,r.first_seconds,`${r.pd}/${r.oe}/${r.cn}`,JSON.stringify(r.decoded_fields),r.payload_hex]))}
document.getElementById('source').textContent=d.file;
const cards=[['Ensemble',d.ensemble_id||'Unknown'],['Frames',d.frames],['Valid FIBs',d.valid_fibs],['CRC failures',d.invalid_fibs],['Mapped services',d.services.length],...Object.entries(d.fig_occurrences)];
cards.forEach(([k,v])=>{const c=document.createElement('div');c.className='card';const name=document.createElement('small');name.textContent=k;const value=document.createElement('h2');value.textContent=v;c.append(name,value);document.getElementById('cards').append(c)});renderServices();renderFigs();</script></html>'''
    out=Path(out);out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(page.replace('const d=DATA;', 'const d='+payload+';'),encoding='utf-8')
    out.with_suffix('.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
    return data

if __name__=='__main__':
    p=argparse.ArgumentParser(description='ETI(NI) native FIG interactive report')
    p.add_argument('eti');p.add_argument('--output',default='fig_report.html');p.add_argument('--frames',type=int,default=1000000)
    a=p.parse_args();d=generate(a.eti,a.output,a.frames)
    print('Saved',a.output,'frames',d['frames'],'FIB CRC failures',d['invalid_fibs'],'FIG records',len(d['records']))
