"""Conservative FIG 0/21 frequency-information parser (FM RDS bearer)."""

def decode_fig21(payload):
    if not payload or payload[0]&31!=21:raise ValueError('Not FIG 0/21')
    if payload[0]&0x20:raise ValueError('Unexpected P/D flag')
    regions=[];i=1
    while i<len(payload):
        if i+2>len(payload):raise ValueError('Truncated region header')
        a,b=payload[i:i+2];i+=2
        region=(a<<3)|(b>>5);size=b&31
        if i+size>len(payload):raise ValueError('Truncated region payload')
        end=i+size;entries=[]
        while i<end:
            if i+3>end:raise ValueError('Truncated frequency identifier')
            ident=int.from_bytes(payload[i:i+2],'big');ctl=payload[i+2];i+=3
            rm=ctl>>4;continuity=bool(ctl&8);length=ctl&7
            if i+length>end:raise ValueError('Truncated frequency list')
            raw=payload[i:i+length];i+=length
            item={'identifier':f'0x{ident:04X}','rm':rm,'continuity':continuity,
                  'raw_hex':raw.hex(' ').upper(),'frequencies_mhz':[],
                  'status':'unsupported_bearer'}
            if rm==8:
                # FM RDS: one 8-bit frequency code per entry, 100 kHz steps.
                item['bearer']='FM RDS';item['status']='decoded'
                item['frequencies_mhz']=[round(87.5+v/10,1) for v in raw if v<=205]
                item['invalid_codes']=[v for v in raw if v>205]
            elif rm==0:
                item['bearer']='DAB ensemble'
            else:item['bearer']='Other'
            entries.append(item)
        regions.append({'region_id':region,'entries':entries})
    return regions

def frequency_index(fig):
    index={}
    for record in fig.get('records',[]):
        if record.get('extension')!=21:continue
        try:regions=decode_fig21(bytes.fromhex(record['payload_hex']))
        except ValueError:continue
        for region in regions:
            for e in region['entries']:
                if e['rm']!=8 or e['status']!='decoded':continue
                pi=e['identifier'].upper()
                for freq in e['frequencies_mhz']:
                    index.setdefault(pi,set()).add(freq)
    return {pi:sorted(values) for pi,values in index.items()}
