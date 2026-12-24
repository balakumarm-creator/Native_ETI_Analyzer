"""Conservative service attribution for decoded FIG observations."""
from collections import defaultdict

def summarize(fig, service_rows):
    from fig06_linking import link_summaries
    links=link_summaries(fig,service_rows)
    from fig21_frequency import frequency_index
    fm_frequencies=frequency_index(fig)
    result=[]
    for row in service_rows:
        sid=str(row.get('service_id','')).upper()
        matched=[]
        for record in fig.get('records',[]):
            # Only FIG 0/13 has a service identifier at this position in the
            # currently supported decoder. Other FIGs require semantic linking.
            if record.get('extension')!=13 or record.get('pd')!=0:
                continue
            payload=bytes.fromhex(record['payload_hex'])
            if len(payload)<4:continue
            candidate=f'0x{int.from_bytes(payload[1:3],"big"):04X}'
            if candidate.upper()==sid:
                matched.append({'fig':record['fig'],'occurrences':record['occurrences'],
                    'first_seconds':record['first_seconds'],
                    'decoded_fields':record['decoded_fields'],
                    'payload_hex':record['payload_hex']})
        result.append({'service':row.get('label',row.get('name','')),
                       'service_id':sid,'fig_0_13':matched,'fig_0_6_links':links.get(sid,[]),
                       'fm_frequencies_by_pi':{pi:fm_frequencies.get(pi,[]) for link in links.get(sid,[]) for pi in [m['id'].upper() for m in link['members'] if m['kind']=='RDS PI']},
                       'fig_0_13_occurrences':sum(x['occurrences'] for x in matched),
                       'other_figs':'Ensemble-wide/unattributed; see FIG section'})
    return result
