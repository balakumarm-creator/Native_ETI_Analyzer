"""FIG extended decoder with explicit confidence and malformed-record handling.
Does not claim full ETSI compliance for 0/6 and 0/21.
"""
from fig_field_decoder import decode as base_decode

ANNOUNCEMENT_TYPES = (
    'alarm','road_traffic','transport','warning','news','weather',
    'event','special_event','programme_information','sport','financial',
    'reserved_11','reserved_12','reserved_13','reserved_14','reserved_15'
)

def decode(ext, payload):
    result=base_decode(ext,payload)
    if not payload:
        return result
    body=payload[1:]
    result['fig_extension']=ext
    result['pd']=(payload[0]>>5)&1
    result['oe']=(payload[0]>>6)&1
    result['cn']=(payload[0]>>7)&1
    result['raw_body_hex']=body.hex(' ').upper()
    result['conformance']='not independently verified'
    if ext==18 and len(body)>=5:
        flags=int.from_bytes(body[2:4],'big')
        result['announcement_types_by_bit']={name:bool(flags & (1 << (15-i))) for i,name in enumerate(ANNOUNCEMENT_TYPES)}
        result['cluster_count_field_raw']=body[4]
        result['reserved_cluster_count_bits']=body[4]>>5
        result['conformance']='field-level provisional; validate flag mapping against ETSI'
    elif ext==19 and len(body)>=4:
        flags=int.from_bytes(body[1:3],'big')
        result['active_announcement_flags_hex']=f'0x{flags:04X}'
        result['subchannel_region_byte_raw']=body[3]
        result['conformance']='partial: subchannel/region variants not resolved'
    elif ext==6:
        result['conformance']='partial: linkage-set number and service-list variants not resolved'
    elif ext==21:
        result['conformance']='partial: R&M frequency-list decoding not implemented'
        result['frequency_mhz']=None
        result['bearer_type']=None
    return result
