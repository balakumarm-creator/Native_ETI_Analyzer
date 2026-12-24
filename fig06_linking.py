"""FIG 0/6 service-linking fields, with conservative service attribution."""

def decode_fig06(payload):
    if not payload or (payload[0] & 31)!=6: raise ValueError('Not FIG 0/6')
    pd=(payload[0]>>5)&1; oe=(payload[0]>>6)&1; cn=(payload[0]>>7)&1
    i=1; out=[]
    while i<len(payload):
        if i+2>len(payload): raise ValueError('Truncated linking header')
        a,b=payload[i:i+2];i+=2
        entry={'lsn':((a&15)<<8)|b,'active':bool(a&0x40),
               'hard_link':bool(a&0x20),'international':bool(a&0x10),
               'oe':oe,'pd':pd,'cn':cn,'ids_present':bool(a&0x80),'members':[]}
        if not entry['ids_present']:
            entry['status']='change_event_indication';out.append(entry);continue
        if i>=len(payload):raise ValueError('Truncated list qualifier')
        q=payload[i];i+=1;n=q&15
        if pd:
            if q>>4 or n>6:raise ValueError('Invalid data-service list')
            width=4;qual='DAB data SId'
        else:
            if q&0x80 or n>(8 if entry['international'] else 12):raise ValueError('Invalid programme list')
            qualifier=(q>>5)&3;entry['shorthand']=bool(q&0x10)
            qual=['DAB SId','RDS PI','AM/FM without RDS','DRM/AMSS'][qualifier]
            entry['id_list_qualifier']=qualifier
            width=3 if entry['international'] or qualifier==3 else 2
        entry['qualifier']=qual
        for j in range(n):
            if i+width>len(payload):raise ValueError('Truncated identifier list')
            chunk=payload[i:i+width];i+=width
            # International entries carry ECC; retain it separately.
            member={'id':f'0x{int.from_bytes(chunk[-(4 if pd else 2):],"big"):0{8 if pd else 4}X}',
                    'kind':qual,'raw':chunk.hex().upper()}
            if width==3:member['ecc']=f'0x{chunk[0]:02X}'
            if not pd and oe==0 and cn==0 and j==0:
                member['kind']='DAB SId'
                member['first_local_service']=True
            entry['members'].append(member)
        entry['status']='decoded';out.append(entry)
    return out

def link_summaries(fig,service_rows):
    output={str(r['service_id']).upper():[] for r in service_rows}
    for rec in fig.get('records',[]):
        if rec.get('extension')!=6:continue
        try: links=decode_fig06(bytes.fromhex(rec['payload_hex']))
        except ValueError:continue
        for link in links:
            if link['status']!='decoded' or link['pd']!=0:continue
            for sid in output:
                # Only explicitly DAB-qualified members are attributed.
                if any(m['kind']=='DAB SId' and m['id'].upper()==sid for m in link['members']):
                    output[sid].append({**link,'occurrences':rec['occurrences'],
                                        'first_seconds':rec['first_seconds']})
    return output
