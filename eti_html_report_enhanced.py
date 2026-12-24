"""Enhanced DLS/DL+/SLS report. DL+ is displayed only if supplied by a decoder."""
from pathlib import Path
from html import escape
from eti_html_report import write_html_report as original_write

def _e(x):return escape(str(x),quote=True)

def write_html_report(result,filename):
    path=Path(original_write(result,filename))
    html=path.read_text(encoding='utf-8')
    tags=result.get('dlplus_tags') or result.get('dlplus') or []
    rows=[]
    for i,t in enumerate(tags,1):
        if not isinstance(t,dict):continue
        rows.append('<tr><td>'+str(i)+'</td><td>'+_e(t.get('elapsed_seconds','N/A'))+'</td><td>'+_e(t.get('content_type',t.get('type','Unknown')))+'</td><td>'+_e(t.get('text',''))+'</td><td>'+_e(t.get('start',''))+'</td><td>'+_e(t.get('length',''))+'</td></tr>')
    section='''<section><h2>Dynamic Label Plus (DL+)</h2>
<p>DL+ tags are displayed only when supplied by a validated decoder. A missing tag is not proof that DL+ was not transmitted.</p>
<div class="scroll"><table><thead><tr><th>#</th><th>Elapsed time (s)</th><th>Content type</th><th>Tagged text</th><th>Start</th><th>Length</th></tr></thead><tbody>'''+(''.join(rows) if rows else '<tr><td colspan="6">No decoded DL+ tags available. Native DL+ PAD decoding is not yet implemented.</td></tr>')+'''</tbody></table></div></section>'''
    meta='<section><h2>Selected service and recording scope</h2><table><tbody>'
    for key,label in [('ensemble_id','Ensemble ID'),('service_id','Service ID'),('service_label','Service'),('subchannel_position','ETI stream position'),('frames_processed','Frames processed')]:
        meta+='<tr><th>'+_e(label)+'</th><td>'+_e((result.get(key) if result.get(key) is not None else 'Not available'))+'</td></tr>'
    meta+='</tbody></table><p>Events refer only to the analyzed selected stream. DLS/SLS extraction and event timestamps remain experimental.</p></section>'
    # Service catalog is separate from the selected-service metadata.
    catalog_rows = result.get('service_catalog') or []
    headers = ['Ensemble ID', 'Service', 'Service ID', 'SubChId', 'ETI position', 'Bitrate (kbps)']
    catalog_html = '<section id="service-catalog"><h2>Discovered services</h2><div class="scroll"><table><thead><tr>'
    catalog_html += ''.join('<th>' + _e(x) + '</th>' for x in headers) + '</tr></thead><tbody>'
    for row in catalog_rows:
        values = [result.get('ensemble_id'), row.get('label'), row.get('service_id'), row.get('subchannel_id'), row.get('eti_position'), row.get('bitrate_kbps')]
        catalog_html += '<tr>' + ''.join('<td>' + _e(v if v is not None else 'Not available') + '</td>' for v in values) + '</tr>'
    if not catalog_rows:
        catalog_html += '<tr><td colspan="6">No service mapping decoded for this recording.</td></tr>'
    catalog_html += '</tbody></table></div></section>'
    # Insert before the report's first content section, preserving existing DLS/SLS content and embedded images.
    marker='<section><h2>Dynamic Label (DLS)</h2>'
    if marker in html:html=html.replace(marker,meta+catalog_html+marker,1)
    else:html=html.replace('</body>',meta+catalog_html+'</body>',1)
    marker='<section><h2>DLS diagnostics</h2>'
    if marker in html:html=html.replace(marker,section+marker,1)
    fig=result.get('fig_analysis', {})
    rows=[]
    import json
    for r in fig.get('records', []):
        cells=[r.get('fig',''),r.get('name',''),r.get('first_seconds',''),r.get('occurrences',0),json.dumps(r.get('decoded_fields',{}),ensure_ascii=False),r.get('payload_hex','')]
        rows.append('<tr data-fig="'+_e(cells[0])+'">'+''.join('<td>'+_e(x)+'</td>' for x in cells)+'</tr>')
    summary='; '.join(_e(k)+': '+_e(v) for k,v in sorted(fig.get('fig_occurrences',{}).items()))
    section='<section id="fig-analysis"><h2>Ensemble FIG decoding</h2><p>Ensemble-wide FIC; not restricted to the selected audio service. Some FIG field interpretations are provisional.</p>'
    section+='<p>Valid FIBs: '+_e(fig.get('valid_fibs','N/A'))+'; CRC failures: '+_e(fig.get('invalid_fibs','N/A'))+'; '+summary+'</p>'
    section+='<label>FIG filter <select onchange="document.querySelectorAll(\'#fig-rows tr[data-fig]\').forEach(r=>r.hidden=this.value!==\'all\' && r.dataset.fig!==this.value)"><option value="all">All</option>'
    section+=''.join('<option>'+x+'</option>' for x in ['0/6','0/13','0/18','0/19','0/21'])+'</select></label>'
    section+='<div class="scroll"><table><thead><tr>'+''.join('<th>'+x+'</th>' for x in ['FIG','Function','First seen (s)','Occurrences','Decoded fields and status','Raw FIG payload'])+'</tr></thead><tbody id="fig-rows">'
    section+=''.join(rows) if rows else '<tr><td colspan="6">No target FIGs in analyzed frames.</td></tr>'
    section+='</tbody></table></div></section>'
    html=html.replace('</body>',section+'</body>',1)
    service_rows=[]
    for item in result.get('per_service_fig',[]):
        details='; '.join(str(x.get('decoded_fields',{})) for x in item['fig_0_13'])
        linking='; '.join('LSN '+str(x['lsn'])+' ('+('active' if x['active'] else 'inactive')+', '+('hard' if x['hard_link'] else 'soft')+')' for x in item.get('fig_0_6_links',[]))
        fm_pi='; '.join(f"LSN {link['lsn']}: " + ', '.join(m['id'] for m in link['members'] if m['kind']=='RDS PI') for link in item.get('fig_0_6_links',[]) if any(m['kind']=='RDS PI' for m in link['members']))
        freq='; '.join(pi+': '+(', '.join(str(v)+' MHz' for v in values) if values else 'frequency not signalled') for pi,values in item.get('fm_frequencies_by_pi',{}).items())
        vals=[item['service'] or item['service_id'],item['service_id'],item['fig_0_13_occurrences'],details or 'No attributable FIG 0/13 observed',linking or 'No attributable FIG 0/6 observed',fm_pi or 'No mapped RDS PI observed',freq or 'No linked FM frequency observed']
        service_rows.append('<tr>'+''.join('<td>'+_e(v)+'</td>' for v in vals)+'</tr>')
    per_service='<section><h2>Per-service FIG summaries</h2><p>FIG 0/13 user applications attributed by service ID where possible. FIG 0/6 links are associated only when an explicit DAB service identifier is present. RDS PI codes are identifiers, not FM frequencies. Other FIGs remain ensemble-wide or unattributed.</p><table><thead><tr><th>Service</th><th>Service ID</th><th>FIG 0/13 transmissions</th><th>Decoded details</th><th>FIG 0/6 linking</th><th>FM RDS PI mapping</th><th>FIG 0/21 FM frequencies</th></tr></thead><tbody>'+''.join(service_rows)+'</tbody></table></section>'
    html=html.replace('</body>',per_service+'</body>',1)
    # Reorder all top-level report sections while preserving their original markup.
    import re
    section_pattern = re.compile(r'<section\b[^>]*>.*?</section>', re.DOTALL)
    sections = section_pattern.findall(html)
    desired = ['Selected service and recording scope', 'Discovered services',
               'DLS / DL+ / SLS occurrence timeline', 'Ensemble FIG decoding',
               'Per-service FIG summaries']
    def heading(block):
        match = re.search(r'<h2[^>]*>(.*?)</h2>', block, re.DOTALL)
        return re.sub(r'<[^>]+>', '', match.group(1)).strip() if match else ''
    ordered = []
    for title in desired:
        ordered.extend(x for x in sections if heading(x) == title)
    ordered.extend(x for x in sections if heading(x) not in desired)
    html = section_pattern.sub('', html)
    # Place all sections within <main>, ahead of the original footer.
    anchor = '<footer>'
    if anchor in html:
        html = html.replace(anchor, '\n'.join(ordered) + '\n' + anchor, 1)
    else:
        html = html.replace('</main>', '\n'.join(ordered) + '</main>', 1)
    path.write_text(html,encoding='utf-8')
    return str(path)
