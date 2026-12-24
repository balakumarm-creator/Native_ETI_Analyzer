"""Conservative FIG 0 field decoding; ambiguous layouts remain explicit."""
def decode(ext, payload):
    if not payload: return {'status':'truncated'}
    b=payload[1:]; pd=(payload[0]>>5)&1
    result={'status':'partial','unparsed_hex':b.hex(' ').upper()}
    if ext==13:
        services=[]; pos=0; sid_len=4 if pd else 2
        while pos+sid_len+1<=len(b):
            sid=int.from_bytes(b[pos:pos+sid_len],'big');pos+=sid_len
            control=b[pos];pos+=1
            scids=control>>4; n=control&15
            apps=[]
            for _ in range(n):
                if pos+2>len(b):break
                word=int.from_bytes(b[pos:pos+2],'big');pos+=2
                app_type=word>>5;length=word&31
                if pos+length>len(b):break
                apps.append({'user_application_type':f'0x{app_type:03X}','application_data_hex':b[pos:pos+length].hex(' ').upper()})
                pos+=length
            services.append({'service_id':f'0x{sid:0{sid_len*2}X}','scids':scids,'declared_applications':n,'applications':apps})
            if len(apps)!=n:break
        result.update({'service_applications':services,'unparsed_hex':b[pos:].hex(' ').upper(), 'status':'decoded' if pos==len(b) else 'partial'})
    elif ext==18:
        # Programme service ID, 16-bit announcement support flags, then cluster count and cluster IDs.
        if len(b)>=5:
            sid=int.from_bytes(b[:2],'big');flags=int.from_bytes(b[2:4],'big');count=b[4]&31
            clusters=list(b[5:5+count]);result.update({'service_id':f'0x{sid:04X}','announcement_support_flags':f'0x{flags:04X}','cluster_ids':clusters,'declared_clusters':count,'status':'decoded' if len(clusters)==count and len(b)==5+count else 'partial','unparsed_hex':b[5+len(clusters):].hex(' ').upper()})
    elif ext==19:
        # Cluster ID, announcement switching flags, and region indicator are the common prefix.
        if len(b)>=4:
            result.update({'cluster_id':b[0],'announcement_switching_flags':f'0x{int.from_bytes(b[1:3],"big"):04X}','region_and_subchannel_raw':f'0x{b[3]:02X}','unparsed_hex':b[4:].hex(' ').upper()})
    elif ext==6:
        if b:
            result.update({'linkage_control_raw':f'0x{b[0]:02X}','linkage_set_payload_hex':b[1:].hex(' ').upper()})
    elif ext==21:
        if len(b)>=2:
            result.update({'frequency_information_header_hex':b[:2].hex(' ').upper(),'frequency_records_hex':b[2:].hex(' ').upper()})
    return result
