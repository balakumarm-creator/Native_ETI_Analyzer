"""Offline, dependency-free HTML report for ETI DLS/MOT SLS analysis."""
from datetime import datetime, timezone
from html import escape
from pathlib import Path
import base64


def _text(value):
    return escape(str(value), quote=True)


def _embedded_image(filename):
    """Embed an extracted PNG/JPEG as a base64 data URI."""
    path = Path(filename)
    if not path.is_file():
        return None
    data = path.read_bytes()
    if path.suffix.lower() in ('.jpg', '.jpeg') and data.startswith(b'\xff\xd8\xff'):
        mime = 'image/jpeg'
    elif path.suffix.lower() == '.png' and data.startswith(b'\x89PNG\r\n\x1a\n'):
        mime = 'image/png'
    else:
        return None
    return 'data:' + mime + ';base64,' + base64.b64encode(data).decode('ascii')


def write_html_report(result, filename):
    target = Path(filename)
    target.parent.mkdir(parents=True, exist_ok=True)
    messages = result.get('messages', [])
    slides = result.get('slides', [])
    dls_diag = result.get('dls_diagnostics') or result.get('dabplus_statistics', {}).get('dls_diagnostics') or {}
    stats = result.get('dabplus_statistics') or {
        k: v for k, v in result.items() if k in ('audio_frames', 'valid_dls_groups', 'crc_failed')}
    metrics = [('Codec', result.get('codec', 'Unknown')),
               ('DLS messages', len(messages)), ('SLS images', len(slides)),
               ('Subchannel position', result.get('subchannel_position', 'N/A'))]
    cards = ''.join('<div class="metric"><span>' + _text(k) + '</span><strong>' + _text(v) + '</strong></div>' for k, v in metrics)
    diagnostic_rows = ''.join('<tr><th>' + _text(k.replace('_', ' ').title()) + '</th><td>' + _text(v) + '</td></tr>' for k, v in stats.items() if not isinstance(v, (dict, list)))
    dls_rows = []
    for n, item in enumerate(messages, 1):
        position = item.get('audio_frame', item.get('superframe_offset', item.get('record_index', '?')))
        dls_rows.append('<tr><td>' + str(n) + '</td><td>' + _text(position) + '</td><td>' + _text(item.get('dls', '')) + '</td><td>' + _text(item.get('charset', '?')) + '</td><td>' + _text(item.get('segment_count', '?')) + '</td></tr>')
    diagnostic_labels = {
        'valid_data_groups': 'CRC-valid DLS data groups',
        'crc_failures': 'DLS CRC failures',
        'segment_starts': 'First segments',
        'continuation_segments': 'Continuation segments',
        'toggle_changes': 'Toggle-bit changes',
        'orphan_segments': 'Continuations without first segment',
        'duplicate_segments': 'Repeated segment numbers',
        'abandoned_partial_labels': 'Abandoned partial labels',
        'incomplete_at_end': 'Partial label at end of recording',
        'completed_labels': 'Complete labels',
        'repeated_labels': 'Consecutive identical labels',
        'completed_label_segments_total': 'Segments in completed labels',
        'ignored_command_groups': 'Ignored DLS command groups',
    }
    dls_diag_rows = ''.join('<tr><th>' + _text(label) + '</th><td>' + _text(dls_diag[key]) + '</td></tr>'
                            for key, label in diagnostic_labels.items() if key in dls_diag)
    charsets = dls_diag.get('charset_counts', {})
    charset_rows = ''.join('<tr><th>Charset ' + _text(key) + '</th><td>' + _text(value) + ' completed labels</td></tr>'
                           for key, value in sorted(charsets.items()))
    dls_diag_rows += charset_rows
    dls_diagnostic_html = (dls_diag_rows or '<tr><td colspan="2">DLS counters unavailable for this recording.</td></tr>')
    # Timeline uses elapsed time relative to the first ETI frame, not UTC.
    events=[]
    for item in messages:
        t=item.get('time_seconds')
        if isinstance(t,(int,float)):
            if 'dlplus_tag' in item:
                tag = item['dlplus_tag']
                detail = ('{content_type} [{content_type_id}] | text: {text} | start: {start} | '
                          'length: {length} | IT: {item_toggle} | IR: {item_running} | '
                          'position valid: {position_valid}').format(**tag)
                events.append((t, 'DL+', detail))
            elif 'dls' in item:
                events.append((t,'DLS',item['dls']))
    for slide in slides:
        t=slide.get('time_seconds')
        if isinstance(t,(int,float)):
            events.append((t,'SLS',f"MOT {slide.get('transport_id','?')} ({slide.get('format','image')})"))
    events.sort(key=lambda x:x[0])
    timeline_rows=''.join('<tr><td>'+_text(f'{t:.3f} s')+'</td><td>'+_text(kind)+'</td><td>'+_text(detail)+'</td></tr>' for t,kind,detail in events)
    timeline_section='<section><h2>DLS / DL+ / SLS occurrence timeline</h2><p>Elapsed time from ETI stream start (approximate decoder position, not wall-clock time). DLS time marks message completion; SLS time marks image reconstruction. Missing events are not proof of no transmission.</p><div class="scroll"><table><thead><tr><th>Elapsed time</th><th>Type</th><th>Content</th></tr></thead><tbody>'+ (timeline_rows or '<tr><td colspan="3">No timestamped DLS/DL+/SLS events decoded.</td></tr>') +'</tbody></table></div></section>'
    gallery = []
    for n, slide in enumerate(slides, 1):
        src = _embedded_image(slide.get('filename', ''))
        if src is None:
            continue
        gallery.append('<figure><a href="' + src + '" target="_blank" rel="noopener"><img loading="lazy" src="' + src + '" alt="Extracted MOT slide ' + str(n) + '"></a><figcaption>Slide ' + str(n) + ' | Transport ID ' + _text(slide.get('transport_id', '?')) + ' | ' + _text(slide.get('format', '?')) + ' | ' + _text(slide.get('bytes', '?')) + ' bytes</figcaption></figure>')
    created = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    html = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ETI DLS / SLS Analysis</title>
<style>:root{color-scheme:light dark;--bg:#f4f7fb;--card:#fff;--ink:#17263a;--muted:#52677d;--line:#d9e3ee;--accent:#0866b5} @media(prefers-color-scheme:dark){:root{--bg:#111b28;--card:#1c2a3b;--ink:#f2f6fb;--muted:#b6c5d7;--line:#36485e;--accent:#6bb8ff}} *{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,Arial,sans-serif}.wrap{max-width:1160px;margin:auto;padding:28px 18px}header{padding:22px 24px;border-radius:16px;background:linear-gradient(125deg,#103f74,#067f9c);color:white}h1{margin:0;font-size:27px}h2{font-size:20px;margin:0 0 16px}.meta{opacity:.9;overflow-wrap:anywhere}.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:12px;margin:20px 0}.metric,section{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px}.metric span{display:block;color:var(--muted);font-size:13px}.metric strong{display:block;font-size:24px;margin-top:6px}section{margin:16px 0}table{border-collapse:collapse;width:100%;font-size:14px}th,td{padding:10px 12px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted)}.scroll{overflow-x:auto}.gallery{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:15px}figure{margin:0;border:1px solid var(--line);border-radius:10px;overflow:hidden}figure img{width:100%;height:180px;object-fit:contain;background:#e4eaf1}figcaption{padding:9px;font-size:12px;color:var(--muted)}input{padding:9px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink);width:min(100%,360px);margin-bottom:12px}.empty{color:var(--muted)}footer{color:var(--muted);font-size:12px;margin:25px 0}</style></head><body><main class="wrap">
<header><h1>DAB ETI Analysis Report</h1><div class="meta">DLS text and MOT Slideshow extraction<br>ETI file: ''' + _text(Path(result.get('eti_file', 'Unknown')).name) + '<br>Generated: ' + _text(created) + '''</div></header>
<div class="metrics">''' + cards + '''</div>
''' + timeline_section + '''<section><h2>Dynamic Label (DLS)</h2><label for="filter">Filter decoded labels</label><br><input id="filter" type="search" placeholder="Search DLS text"><div class="scroll"><table id="dls"><thead><tr><th>#</th><th>Audio frame / stream offset</th><th>Decoded text</th><th>Charset</th><th>Segments</th></tr></thead><tbody>''' + (''.join(dls_rows) or '<tr><td colspan="5" class="empty">No complete DLS messages decoded.</td></tr>') + '''</tbody></table></div></section>
<section><h2>DLS diagnostics</h2><p class="empty">Counts reflect only the selected decoded subchannel and analyzed frames. A CRC failure or incomplete label indicates a decoding observation, not a confirmed receiver defect.</p><div class="scroll"><table><tbody>''' + dls_diagnostic_html + '''</tbody></table></div></section>
<section><h2>MOT Slideshow (SLS)</h2><div class="gallery">''' + (''.join(gallery) or '<p class="empty">No complete JPEG/PNG MOT images decoded.</p>') + '''</div></section>
<section><h2>Decoder diagnostics</h2><div class="scroll"><table><tbody>''' + (diagnostic_rows or '<tr><td>No diagnostics available</td></tr>') + '''</tbody></table></div></section>
<footer>Self-contained offline report with embedded slideshow images. Missing DLS/SLS does not prove that a service does not transmit it. Image display timing, MOT header updates, packet-mode MOT and SPI logos are not evaluated. Frame/offset values are decoder positions, not wall-clock timestamps.</footer></main>
<script>const input=document.getElementById('filter');input.addEventListener('input',()=>{const q=input.value.toLowerCase();for(const row of document.querySelectorAll('#dls tbody tr'))row.hidden=!row.textContent.toLowerCase().includes(q)});</script></body></html>'''
    target.write_text(html, encoding='utf-8')
    return str(target)
