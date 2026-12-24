"""FIG 0/2 programme service to stream-audio subchannel mapping."""
from collections import defaultdict
from native_eti_analyzer import frames,parse_frame,crc_ccitt

def map_services(path,limit=0):
    labels={}; components=defaultdict(set); positions={}; stream_lengths={}; ensemble=None
    valid=0; ensemble_id=None
    for _,b in frames(path,limit):
        f=parse_frame(b)
        for s in f['stcs']: positions[s['subchid']]=s['position']; stream_lengths[s['subchid']]=s['stl']
        for i in range(0,len(f['fic']),32):
            fib=f['fic'][i:i+32]
            if len(fib)!=32 or (crc_ccitt(fib[:30])^0xffff)!=int.from_bytes(fib[30:],'big'):continue
            valid+=1;j=0
            while j<30 and fib[j]!=255:
                h=fib[j];size=h&31
                if not size or j+1+size>30:break
                p=fib[j+1:j+1+size];typ=h>>5;j+=size+1
                if typ==1 and len(p)>=19 and (p[0]&7)==1 and len(p)>=21:
                    sid=int.from_bytes(p[1:3],'big');labels[sid]=p[3:19].decode('latin-1').strip('\x00 ')
                if typ==0 and len(p)>=3 and (p[0]&31)==0:
                    ensemble_id=f'0x{int.from_bytes(p[1:3],"big"):04X}'
                if typ!=0 or len(p)<2 or (p[0]&31)!=2:continue
                pd=(p[0]>>5)&1; k=1
                while k<len(p):
                    sidbytes=4 if pd else 2
                    if k+sidbytes>=len(p):break
                    sid=int.from_bytes(p[k:k+sidbytes],'big');k+=sidbytes
                    count=p[k]&15;k+=1
                    for _ in range(count):
                        if k+2>len(p):break
                        a,b=p[k:k+2];k+=2
                        tmid=a>>6
                        if tmid==0:components[sid].add(b>>2)
    rows=[]
    for sid in sorted(set(labels)|set(components)):
        for sub in sorted(components.get(sid,[])):
            rows.append({'service_id':f'0x{sid:04X}','label':labels.get(sid,''),'subchannel_id':sub,'eti_position':positions.get(sub),'bitrate_kbps':stream_lengths.get(sub,0)*8//3 if sub in stream_lengths else None})
    return {'ensemble_id':ensemble_id,'valid_fibs':valid,'services_with_labels':len(labels),'mapped_services':len(components),'rows':rows,'unmapped_labels':[{'service_id':f'0x{k:04X}','label':v} for k,v in labels.items() if k not in components]}
