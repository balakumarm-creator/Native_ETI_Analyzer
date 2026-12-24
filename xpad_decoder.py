"""X-PAD CI and Dynamic Label decoder for extracted PAD frames.

Input: JSON list of {service_id, fpad_hex, xpad_hex} records.
The X-PAD bytes are in transmitted (reversed) order, as in DABlin's PADDecoder.
This module does not extract PAD frames from DAB+ superframes or ETI itself.
"""
import json
from pathlib import Path

CI_LENGTHS = (4, 6, 8, 12, 16, 24, 32, 48)


def crc16_dab(data):
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ (0x1021 if crc & 0x8000 else 0)) & 0xFFFF
    return crc ^ 0xFFFF


DLPLUS_TYPES = {0:'DUMMY',1:'ITEM.TITLE',2:'ITEM.ALBUM',3:'ITEM.TRACKNUMBER',4:'ITEM.ARTIST',5:'ITEM.COMPOSITION',6:'ITEM.MOVEMENT',7:'ITEM.CONDUCTOR',8:'ITEM.COMPOSER',9:'ITEM.BAND',10:'ITEM.COMMENT',11:'ITEM.GENRE'}

def decode_dlplus_tags(payload, dls_text=None):
    """Decode a reassembled DL+ tags command, excluding DLS command headers/CRC.

    ETSI TS 102 980 section 7.3: command nibble, IT, IR, NT; 3 bytes/tag.
    Position and length marker are character offsets, length marker is N-1.
    """
    if not payload or payload[0] >> 4 != 0:
        raise ValueError('Not a DL+ tags command')
    count = (payload[0] & 3) + 1
    if len(payload) != 1 + 3 * count:
        raise ValueError('DL+ tags command length mismatch')
    item_toggle, item_running = bool(payload[0] & 8), bool(payload[0] & 4)
    tags = []
    for i in range(count):
        ct, start, lm = (v & 0x7f for v in payload[1+i*3:4+i*3])
        length = lm + 1
        valid = dls_text is not None and start + length <= len(dls_text)
        tags.append({'content_type_id':ct,'content_type':DLPLUS_TYPES.get(ct, f'TYPE_{ct}'),
                     'start':start,'length':length,'text':dls_text[start:start+length] if valid and ct else '',
                     'position_valid':valid,'item_toggle':item_toggle,'item_running':item_running})
    return tags


class XPadDecoder:
    def __init__(self):
        self.previous = None
        self.group = bytearray()
        self.toggle = None
        self.parts = {}
        self.charset = 0
        self.labels = []
        from mot_slideshow import MOTSlideshow
        self.mot = MOTSlideshow()
        self.mot_app_type = 12
        self.dgli_buffer = bytearray()
        self.mot_buffer = bytearray()
        self.mot_expected = None
        self.slides = []
        self.groups_valid = 0
        self.groups_crc_failed = 0
        self.dls_starts = 0
        self.dls_continuations = 0
        self.dls_toggle_changes = 0
        self.dls_orphan_segments = 0
        self.dls_duplicate_segments = 0
        self.dls_completed = 0
        self.dls_last_text = None
        self.dls_repeated_labels = 0
        self.dls_charset_counts = {}
        self.dls_segments_in_label = 0
        self.dls_completed_segments = 0
        self.dls_abandoned_labels = 0
        self.dls_group_commands_ignored = 0
        self.dlplus_tags = []
        self.dlplus_commands = 0
        self.dlplus_crc_failed = 0
        self.dlplus_segments = {}
        self.dlplus_link = None

    def dls_diagnostics(self):
        return {
            'valid_data_groups': self.groups_valid,
            'crc_failures': self.groups_crc_failed,
            'segment_starts': self.dls_starts,
            'continuation_segments': self.dls_continuations,
            'toggle_changes': self.dls_toggle_changes,
            'orphan_segments': self.dls_orphan_segments,
            'duplicate_segments': self.dls_duplicate_segments,
            'abandoned_partial_labels': self.dls_abandoned_labels,
            'incomplete_at_end': bool(self.parts),
            'completed_labels': self.dls_completed,
            'repeated_labels': self.dls_repeated_labels,
            'completed_label_segments_total': self.dls_completed_segments,
            'ignored_command_groups': self.dls_group_commands_ignored,
            'charset_counts': self.dls_charset_counts,
        }

    def feed(self, fpad, xpad):
        if len(fpad) != 2:
            raise ValueError('F-PAD must contain exactly two bytes')
        fpad_type = fpad[0] >> 6
        indicator = (fpad[0] >> 4) & 3
        ci_present = bool(fpad[1] & 2)
        if fpad_type != 0 or indicator not in (1, 2):
            self.previous = None
            return []
        data = xpad[::-1]
        cis = []
        offset = 0
        if ci_present:
            if indicator == 1:
                if not data: return []
                kind = data[0] & 31
                offset = 1
                if kind: cis = [(kind, 4)]
            else:
                for i in range(min(4, len(data))):
                    ci = data[i]
                    offset += 1
                    if (ci & 31) == 0: break
                    cis.append((ci & 31, CI_LENGTHS[ci >> 5]))
        elif self.previous:
            cis = [self.previous]
        self.previous = None
        out = []
        for kind, length in cis:
            if offset + length > len(data):
                break
            chunk = data[offset:offset+length]
            offset += length
            if kind == 1:
                self.dgli_buffer.extend(chunk)
                if len(self.dgli_buffer) >= 4:
                    group = bytes(self.dgli_buffer[:4])
                    self.dgli_buffer.clear()
                    if crc16_dab(group[:2]) == int.from_bytes(group[2:], 'big'):
                        self.mot_expected = ((group[0] & 0x3f) << 8) | group[1]
                    else:
                        self.mot_expected = None
                self.previous = (1, length)
            elif kind in (self.mot_app_type, self.mot_app_type + 1):
                if kind == self.mot_app_type:
                    self.mot_buffer.clear()
                if self.mot_expected is not None:
                    self.mot_buffer.extend(chunk)
                    if len(self.mot_buffer) >= self.mot_expected:
                        dg = bytes(self.mot_buffer[:self.mot_expected])
                        self.slides.extend(self.mot.feed_group(dg))
                        self.mot_buffer.clear()
                        self.mot_expected = None
                self.previous = (self.mot_app_type + 1, length)
            elif kind in (2, 3):
                if kind == 2: self.group.clear()
                elif not self.group: continue
                self.group.extend(chunk)
                out.extend(self._consume_groups())
                self.previous = (3, length)
        return out

    def _consume_groups(self):
        results = []
        if len(self.group) < 4: return results
        prefix = self.group[0]
        if prefix & 0x10:
            command = prefix & 0x0f
            if command not in (1, 2):
                self.group.clear()
                return results
            # DL+ length is in the second byte, not the command nibble.
            if len(self.group) < 2:
                return results
            field_len = ((self.group[1] & 0x0f) + 1) if command == 2 else 0
            needed = 2 + field_len + 2
            if len(self.group) < needed:
                return results
            raw = bytes(self.group[:needed]); self.group.clear()
            if crc16_dab(raw[:-2]) != int.from_bytes(raw[-2:], 'big'):
                self.dlplus_crc_failed += 1
                return results
            if command == 1:
                self.dls_last_text = None
                self.dlplus_segments.clear()
                return results
            self.dlplus_commands += 1
            link = bool(prefix & 0x80)
            if self.dlplus_link is not None and link != self.dlplus_link:
                self.dlplus_segments.clear()
            self.dlplus_link = link
            first = bool(prefix & 0x40)
            last = bool(prefix & 0x20)
            number = 0 if first else (raw[1] & 7)
            if first:
                self.dlplus_segments.clear()
            if not first and not self.dlplus_segments:
                return results
            self.dlplus_segments[number] = raw[2:-2]
            if last and all(i in self.dlplus_segments for i in range(number + 1)):
                payload = b''.join(self.dlplus_segments[i] for i in range(number + 1))
                self.dlplus_segments.clear()
                try:
                    tags = decode_dlplus_tags(payload, self.dls_last_text)
                except ValueError:
                    return results
                self.dlplus_tags.extend(tags)
                for tag in tags:
                    results.append({'dlplus_tag':tag, 'dlplus_link':link,
                                    'dls':self.dls_last_text})
            return results
        field_len = (prefix & 15) + 1
        needed = field_len + 4
        if len(self.group) < needed: return results
        raw = bytes(self.group[:needed])
        self.group.clear()
        if crc16_dab(raw[:-2]) != int.from_bytes(raw[-2:], 'big'):
            self.groups_crc_failed += 1
            return results
        self.groups_valid += 1
        first = bool(prefix & 0x40)
        last = bool(prefix & 0x20)
        toggle = bool(prefix & 0x80)
        if self.toggle is not None and toggle != self.toggle:
            self.dls_toggle_changes += 1
            if self.parts:
                self.dls_abandoned_labels += 1
            self.parts = {}
        self.toggle = toggle
        if first:
            self.dls_starts += 1
            if self.parts:
                self.dls_abandoned_labels += 1
            self.parts = {}
            self.charset = raw[1] >> 4
            number = 0
        else:
            self.dls_continuations += 1
            number = raw[1] & 7
            if not self.parts:
                self.dls_orphan_segments += 1
                return results
        if number in self.parts:
            self.dls_duplicate_segments += 1
        self.parts[number] = raw[2:-2]
        if last and all(n in self.parts for n in range(number + 1)):
            value = b''.join(self.parts[n] for n in range(number + 1))
            if self.charset == 15:
                text = value.decode('utf-8', errors='replace')
            else:
                # EBU Latin repertoire is not identical to ISO-8859-1.
                # Keep bytes available in hex to avoid claiming perfect character mapping.
                text = value.decode('latin-1', errors='replace')
            self.dls_completed += 1
            self.dls_completed_segments += number + 1
            self.dls_charset_counts[str(self.charset)] = self.dls_charset_counts.get(str(self.charset), 0) + 1
            if text == self.dls_last_text:
                self.dls_repeated_labels += 1
            self.dls_last_text = text
            self.parts = {}
            results.append({'dls': text, 'segment_count': number + 1, 'charset': self.charset, 'raw_hex': value.hex(),
                            'charset_note': 'ISO-8859-1 fallback for non-UTF-8; EBU Latin mapping not implemented' if self.charset != 15 else 'UTF-8'})
        return results


def decode_xpad_json(path):
    records = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(records, list): raise ValueError('Expected JSON list')
    decoders = {}
    messages = []
    for index, item in enumerate(records):
        service = str(item.get('service_id', 'unknown'))
        decoder = decoders.setdefault(service, XPadDecoder())
        fpad = bytes.fromhex(item['fpad_hex'])
        xpad = bytes.fromhex(item['xpad_hex'])
        for result in decoder.feed(fpad, xpad):
            messages.append({'service_id': service, 'record_index': index, **result})
    return {'messages': messages, 'statistics': {service: {'valid_groups': d.groups_valid,
            'crc_failed': d.groups_crc_failed} for service, d in decoders.items()}}
