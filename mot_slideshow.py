"""MOT Slideshow (header mode) data-group/segment reassembly.

Supports CRC-protected MOT header/body data groups with transport IDs,
segmentation, JPEG and PNG. X-PAD routing is implemented in xpad_decoder.py.
"""
from collections import defaultdict
from xpad_decoder import crc16_dab


class MOTSlideshow:
    def __init__(self):
        self.objects = {}
        self.completed = set()
        self.bad_groups = 0
        self.good_groups = 0

    def feed_group(self, group):
        """Feed a complete MOT data group including 2-byte CRC; return images."""
        if len(group) < 13 or crc16_dab(group[:-2]) != int.from_bytes(group[-2:], 'big'):
            self.bad_groups += 1
            return []
        flags = group[0]
        kind = flags & 15
        if (flags & 0x70) != 0x70 or kind not in (3, 4):
            return []
        off = 2
        if flags & 0x80:
            off += 2
        if off + 5 > len(group)-2:
            return []
        last = bool(group[off] & 0x80)
        number = ((group[off] & 0x7f) << 8) | group[off+1]
        access = group[off+2]
        off += 3
        if not access & 0x10 or (access & 15) < 2:
            return []
        access_len = access & 15
        if off + access_len + 2 > len(group)-2:
            return []
        tid = int.from_bytes(group[off:off+2], 'big')
        off += access_len
        size = ((group[off] & 31) << 8) | group[off+1]
        off += 2
        if off + size != len(group)-2:
            return []
        if tid not in self.objects:
            self.objects[tid] = {'header': {}, 'body': {}, 'header_last': None,
                                 'body_last': None}
        obj = self.objects[tid]
        key = 'header' if kind == 3 else 'body'
        obj[key].setdefault(number, group[off:off+size])
        if last:
            obj[key+'_last'] = number
        self.good_groups += 1
        if obj['header_last'] is None or obj['body_last'] is None:
            return []
        if any(n not in obj['header'] for n in range(obj['header_last']+1)):
            return []
        if any(n not in obj['body'] for n in range(obj['body_last']+1)):
            return []
        header = b''.join(obj['header'][n] for n in range(obj['header_last']+1))
        body = b''.join(obj['body'][n] for n in range(obj['body_last']+1))
        if len(header) < 7:
            return []
        body_size = (header[0]<<20)|(header[1]<<12)|(header[2]<<4)|(header[3]>>4)
        header_size = ((header[3]&15)<<9)|(header[4]<<1)|(header[5]>>7)
        content_type = (header[5]&0x7f)>>1
        subtype = ((header[5]&1)<<8)|header[6]
        if header_size != len(header) or body_size != len(body) or content_type != 2:
            return []
        # MOT content type Image (2), subtypes JFIF (1) and PNG (3).
        if subtype == 1 and body.startswith(b'\xff\xd8\xff'):
            extension = 'jpg'
        elif subtype == 3 and body.startswith(b'\x89PNG\r\n\x1a\n'):
            extension = 'png'
        else:
            return []
        identity = (tid, body_size, hash(body))
        if identity in self.completed:
            return []
        self.completed.add(identity)
        # Allow repeated carousel to replace an object using same transport ID.
        del self.objects[tid]
        return [{'transport_id': tid, 'extension': extension, 'image': body,
                 'body_size': body_size, 'content_subtype': subtype}]


def save_slides(slides, output_dir, service_id='service'):
    """Save verified MOT image payloads with safe generated filenames."""
    from pathlib import Path
    import re
    folder = Path(output_dir)
    folder.mkdir(parents=True, exist_ok=True)
    safe_service = re.sub(r'[^A-Za-z0-9_-]', '_', str(service_id))[:48]
    result = []
    for index, slide in enumerate(slides):
        ext = slide['extension']
        if ext not in ('jpg', 'png'):
            continue
        name = f'{safe_service}_mot_{slide["transport_id"]:04x}_{index:04d}.{ext}'
        target = folder / name
        target.write_bytes(slide['image'])
        result.append({'transport_id': slide['transport_id'], 'filename': str(target),
                       'format': ext.upper(), 'bytes': len(slide['image']), 'time_seconds': slide.get('time_seconds')})
    return result
