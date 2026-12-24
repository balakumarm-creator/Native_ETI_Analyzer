"""DAB+ RS-superframe/AAC-DSE PAD extraction (ETSI TS 102 563).

Accepts the RS-coded .dab stream written by etisnoop -d. reedsolo is optional
for FEC; when absent, firecode and AU CRC must pass on uncorrected data.
"""
from pathlib import Path
from xpad_decoder import XPadDecoder, crc16_dab
from mot_slideshow import save_slides


def firecode(data):
    """16-bit Firecode over 9-byte DAB+ superframe header (poly 0x782F)."""
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ (0x782F if crc & 0x8000 else 0)) & 0xffff
    return crc


def correct_rs_superframe(frame):
    """Correct interleaved shortened RS(120,110) codewords if reedsolo exists."""
    try:
        import reedsolo
    except ImportError:
        return frame, False, 0
    stride = len(frame) // 120
    if stride == 0 or len(frame) % 120:
        raise ValueError('Invalid DAB+ superframe length')
    result = bytearray(frame)
    corrected = 0
    codec = reedsolo.RSCodec(10, nsize=255, fcr=0, prim=0x11d, generator=2)
    for i in range(stride):
        packet = bytes(result[j*stride+i] for j in range(120))
        try:
            # Shortened RS: pad 135 leading zeros to obtain RS(255,245).
            decoded = codec.decode(b'\x00'*135 + packet)
            fixed = bytes(decoded[1] if isinstance(decoded, tuple) else decoded)
            if len(fixed) == 255:
                fixed = fixed[135:]
            if len(fixed) != 120:
                continue
            for j, b in enumerate(fixed):
                if result[j*stride+i] != b:
                    corrected += 1
                    result[j*stride+i] = b
        except reedsolo.ReedSolomonError:
            continue
    return bytes(result), True, corrected


def au_boundaries(sf):
    if len(sf) < 12 or len(sf) % 120:
        return None
    if firecode(sf[2:11]) != int.from_bytes(sf[:2], 'big'):
        return None
    dac_rate = bool(sf[2] & 0x40)
    sbr = bool(sf[2] & 0x20)
    count = (3 if sbr else 6) if dac_rate else (2 if sbr else 4)
    first = (6 if sbr else 11) if dac_rate else (5 if sbr else 8)
    offsets = [first, (sf[3] << 4) | (sf[4] >> 4)]
    if count >= 3:
        offsets.append(((sf[4] & 15) << 8) | sf[5])
    if count >= 4:
        offsets.append((sf[6] << 4) | (sf[7] >> 4))
    if count == 6:
        offsets.extend([((sf[7] & 15) << 8) | sf[8], (sf[9] << 4) | (sf[10] >> 4)])
    offsets.append(len(sf) // 120 * 110)
    if any(a >= b for a, b in zip(offsets, offsets[1:])):
        return None
    return offsets


def extract_aac_pad(au):
    """DAB+ PAD is in an AAC Data Stream Element at AU start."""
    if len(au) < 4 or au[0] >> 5 != 4:
        return None
    length = au[1]
    start = 2
    if length == 255:
        if len(au) < 5: return None
        length += au[2]
        start = 3
    if length < 2 or start + length > len(au):
        return None
    pad = au[start:start+length]
    return pad[-2:], pad[:-2]


def decode_dabplus_stream(path, service_id='unknown', max_superframes=100000, output_dir=None):
    raw = Path(path).read_bytes()
    # etisnoop .dab contains 5 consecutive 24ms DAB+ subchannel frames
    # per superframe; frame length is 24 * bitrate(kbit/s) / 8 bytes.
    # Discover length from valid Firecode and AU offsets, not guessing bitrate.
    candidate_lengths = [n * 24 for n in range(1, 193)]
    frame_length = None
    for length in candidate_lengths:
        size = 5 * length
        if len(raw) < size:
            continue
        # Scan first few aligned windows to allow an incomplete start.
        for start in range(0, min(len(raw)-size+1, 4*length+1), length):
            if au_boundaries(raw[start:start+size]) is not None:
                frame_length = length
                start_offset = start
                break
        if frame_length is not None:
            break
    if frame_length is None:
        raise ValueError('No DAB+ superframe Firecode found. Check subchannel, recording length, and RS errors.')
    decoder = XPadDecoder()
    messages = []
    slide_times = {}
    stats = {'codec':'DAB+ AAC', 'subchannel_frame_bytes':frame_length,
             'superframes_valid':0, 'superframes_rejected':0,
             'au_crc_failures':0, 'aus_with_pad':0, 'rs_corrected_bytes':0}
    size = 5*frame_length
    offset = start_offset
    while offset + size <= len(raw) and stats['superframes_valid'] + stats['superframes_rejected'] < max_superframes:
        sf = raw[offset:offset+size]
        corrected, rs_enabled, count = correct_rs_superframe(sf)
        stats['rs_corrected_bytes'] += count
        boundaries = au_boundaries(corrected)
        if boundaries is None:
            stats['superframes_rejected'] += 1
            offset += frame_length
            continue
        stats['superframes_valid'] += 1
        for i, (a,b) in enumerate(zip(boundaries, boundaries[1:])):
            au = corrected[a:b]
            if len(au) < 3 or crc16_dab(au[:-2]) != int.from_bytes(au[-2:], 'big'):
                stats['au_crc_failures'] += 1
                continue
            pair = extract_aac_pad(au[:-2])
            if pair is None:
                continue
            stats['aus_with_pad'] += 1
            previous_slides = len(decoder.slides)
            emitted = decoder.feed(*pair)
            for slide in decoder.slides[previous_slides:]:
                slide_times[id(slide)] = round(offset / frame_length * 0.024, 3)
            for msg in emitted:
                messages.append({'service_id':service_id,'superframe_offset':offset,
                                 'au_index':i,'time_seconds':round(offset / frame_length * 0.024,3),**msg})
        offset += size
    stats['rs_decoder_available'] = rs_enabled
    stats['valid_dls_groups'] = decoder.groups_valid
    stats['dls_crc_failures'] = decoder.groups_crc_failed
    stats['dls_diagnostics'] = decoder.dls_diagnostics()
    for slide in decoder.slides:
        slide['time_seconds'] = slide_times.get(id(slide))
    slides = save_slides(decoder.slides, output_dir, service_id) if output_dir else []
    stats['mot_groups_valid'] = decoder.mot.good_groups
    stats['mot_groups_invalid'] = decoder.mot.bad_groups
    return {'messages':messages,'slides':slides,'statistics':stats}
