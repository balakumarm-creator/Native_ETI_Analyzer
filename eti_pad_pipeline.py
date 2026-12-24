"""ETI -> etisnoop subchannel -> MPEG Layer II PAD -> X-PAD -> DLS.
DAB+ AAC/RS superframes are explicitly unsupported by this pipeline.
"""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from xpad_decoder import XPadDecoder
from dabplus_pad import decode_dabplus_stream
from mot_slideshow import save_slides
from eti_html_report import write_html_report

BITRATES_MPEG1_L2 = (0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384)
BITRATES_MPEG2_L2 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)
SAMPLE_RATES = (44100, 48000, 32000)


def mp2_frame_length(header):
    if len(header) < 4 or header[:2] != b'\xff\xfd' and (header[0] != 0xff or header[1] & 0xe0 != 0xe0):
        return 0
    value = int.from_bytes(header[:4], 'big')
    version = (value >> 19) & 3
    layer = (value >> 17) & 3
    bitrate_idx = (value >> 12) & 15
    rate_idx = (value >> 10) & 3
    if layer != 2 or version == 1 or rate_idx == 3 or bitrate_idx in (0, 15):
        return 0
    rate = SAMPLE_RATES[rate_idx] // (1 if version == 3 else 2 if version == 2 else 4)
    kbps = (BITRATES_MPEG1_L2 if version == 3 else BITRATES_MPEG2_L2)[bitrate_idx]
    return (144000 * kbps // rate) + ((value >> 9) & 1)


def decode_mp2_pad(path, service_id='unknown', max_audio_frames=100000, output_dir=None):
    decoder = XPadDecoder()
    messages = []
    frames = 0
    invalid = 0
    with open(path, 'rb') as stream:
        while frames < max_audio_frames:
            header = stream.read(4)
            if not header:
                break
            length = mp2_frame_length(header)
            if length < 8 or length > 2048:
                invalid += 1
                if invalid > 32:
                    raise ValueError('Input is not a valid MPEG Layer II stream (possibly DAB+ AAC).')
                stream.seek(-3, 1)
                continue
            body = stream.read(length - 4)
            if len(body) != length - 4:
                break
            # F-PAD is last 2 bytes of MP2 frame; preceding bytes contain
            # reversed X-PAD. Limit the view to 196 bytes (DAB PAD maximum).
            fpad = body[-2:]
            xpad = body[max(0, len(body)-198):-2]
            for item in decoder.feed(fpad, xpad):
                messages.append({'service_id': service_id, 'audio_frame': frames, **item})
            frames += 1
    if not frames:
        raise ValueError('No valid MPEG Layer II audio frames found.')
    slides = save_slides(decoder.slides, output_dir, service_id) if output_dir else []
    return {'codec': 'MPEG Layer II', 'slides': slides, 'audio_frames': frames,
            'messages': messages, 'valid_dls_groups': decoder.groups_valid,
            'crc_failed': decoder.groups_crc_failed, 'dls_diagnostics': decoder.dls_diagnostics()}


def decode_eti_dls(eti_path, executable='etisnoop', subchannel_position=0,
                   max_eti_frames=5000, output_dir=None):
    binary = shutil.which(executable) if not Path(executable).is_file() else executable
    if not binary:
        raise FileNotFoundError('Install etisnoop and add it to PATH.')
    if not 0 <= subchannel_position <= 63:
        raise ValueError('Subchannel position must be 0..63')
    output = Path(output_dir or Path(eti_path).parent)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='eti_dls_') as work:
        cmd = [binary, '-i', str(Path(eti_path).resolve()), '-d', str(subchannel_position),
               '-n', str(max_eti_frames)]
        proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True,
                              errors='replace', timeout=300)
        if proc.returncode:
            raise RuntimeError(f'etisnoop failed: {proc.stderr[-2000:]}')
        candidates = list(Path(work).glob('*.dab')) + list(Path(work).glob('*.mp2'))
        if not candidates:
            raise RuntimeError('No decoded subchannel file produced by etisnoop.')
        result = None
        for candidate in candidates:
            try:
                result = decode_mp2_pad(candidate, f'position:{subchannel_position}', output_dir=output / 'slides')
                break
            except ValueError:
                continue
        if result is None:
            errors = []
            for candidate in candidates:
                try:
                    dab_result = decode_dabplus_stream(candidate, f'position:{subchannel_position}', output_dir=output / 'slides')
                    result = {'codec':'DAB+ AAC', 'messages':dab_result['messages'], 'slides':dab_result['slides'],
                              'dabplus_statistics':dab_result['statistics'], 'dls_diagnostics':dab_result['statistics']['dls_diagnostics']}
                    break
                except ValueError as exc:
                    errors.append(str(exc))
            if result is None:
                raise ValueError('Neither MPEG Layer II nor DAB+ AAC decoding succeeded: ' + '; '.join(errors))
        result['eti_file'] = str(eti_path)
        result['subchannel_position'] = subchannel_position
        destination = output / f'{Path(eti_path).stem}_sub{subchannel_position}_dls.json'
        destination.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
        result['report_file'] = str(destination)
        result['html_report'] = write_html_report(result, output / f'{Path(eti_path).stem}_sub{subchannel_position}_report.html')
        return result
