import http.cookiejar
import io
import json
import math
import os
import struct
import time
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import uuid4
from wave import open as wave_open
from zipfile import ZipFile

from pypdf import PdfReader

from PIL import Image, ImageDraw, ImageFont


BASE = os.environ.get('CONVERTHUB_URL', 'http://localhost:19714')
SESSION = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
OTHER = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))


def request(path, payload=None, method='GET', content_type=None, opener=SESSION):
    header = {'Origin': BASE}
    if content_type:
        header['Content-Type'] = content_type
    if isinstance(payload, dict):
        header['Content-Type'] = 'application/json'
        payload = json.dumps(payload).encode()
    with opener.open(Request(BASE + path, data=payload, headers=header, method=method), timeout=85) as response:
        body = response.read()
        return json.loads(body) if body and response.headers.get('Content-Type', '').startswith('application/json') else body


def upload(name, media_type, content):
    boundary = uuid4().hex
    parts = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
        f'Content-Type: {media_type}\r\n\r\n'
    ).encode() + content + f'\r\n--{boundary}--\r\n'.encode()
    return request('/api/files', parts, 'POST', f'multipart/form-data; boundary={boundary}')


def run_conversion(tool, source, to, settings):
    job = request('/api/jobs', {
        'tool': tool, 'file_ids': [source['id']], 'output': to, 'settings': settings,
    }, 'POST')
    until = time.monotonic() + 40
    while job['status'] not in {'succeeded', 'failed', 'cancelled'} and time.monotonic() < until:
        time.sleep(.25)
        job = request('/api/jobs/' + job['id'])
    assert job['status'] == 'succeeded', (tool, job)
    output = request(job['download_url'])
    try:
        request(job['download_url'], opener=OTHER)
    except HTTPError as exc:
        assert exc.code == 404, exc.code
    else:
        raise AssertionError('Cross-session file access succeeded')
    return output


def verify_office(catalog):
    document = next(tool for tool in catalog if tool['id'] == 'word-to-pdf')
    office_enabled = 'LibreOffice' in document['limitations']
    verify_layout = os.environ.get('VERIFY_OFFICE') in {'1', 'only'}
    if verify_layout:
        assert office_enabled, 'Enable the LibreOffice profile before verifying layout.'
    if not office_enabled or verify_layout:
        from docx import Document

        doc = Document()
        doc.add_heading('Source page one', level=1)
        doc.add_page_break()
        doc.add_heading('Source page two', level=1)
        with io.BytesIO() as package:
            doc.save(package)
            word = upload('fixture.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', package.getvalue())
        pdf = run_conversion('word-to-pdf', word, 'pdf', {})
        parsed = PdfReader(io.BytesIO(pdf))
        if verify_layout:
            assert len(parsed.pages) == 2
            assert 'Source page two' in parsed.pages[1].extract_text()
        else:
            assert 'Source page two' in ''.join(page.extract_text() for page in parsed.pages)
        request('/api/files/' + word['id'], method='DELETE')
        print('DOCX-to-PDF download contains the original text.')


def main():
    health = request('/api/health')
    assert health['status'] == 'ok' and health['workers'] >= 1, health
    catalog = request('/api/catalog')['tools']
    if os.environ.get('VERIFY_OFFICE') == 'only':
        verify_office(catalog)
        return
    ocr = next(tool for tool in catalog if tool['id'] == 'image-ocr')
    assert {'eng', 'urd', 'ara', 'hin'} <= set(ocr['settings'][0]['options']), ocr

    fixture = Image.new('RGB', (700, 130), 'white')
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 43)
    ImageDraw.Draw(fixture).text((26, 20), 'ConvertHub smoke test', font=font, fill='black')
    with io.BytesIO() as png:
        fixture.save(png, 'PNG')
        image = upload('fixture.png', 'image/png', png.getvalue())
    assert image['format'] == 'png' and 'jpg' in image['outputs'], image
    jpg = run_conversion('convert', image, 'jpg', {})
    with Image.open(io.BytesIO(jpg)) as parsed:
        parsed.load()
        assert parsed.format == 'JPEG' and parsed.size == fixture.size
    text = run_conversion('image-ocr', image, 'txt', {'language': 'eng'})
    assert b'smoke test' in text, text
    with io.BytesIO() as scan:
        fixture.save(scan, 'PDF')
        scanned = upload('scanned.pdf', 'application/pdf', scan.getvalue())
    extracted = run_conversion('pdf-ocr-text', scanned, 'txt', {'language': 'eng'})
    assert b'smoke test' in extracted, extracted
    searchable = run_conversion('ocr-pdf', scanned, 'pdf', {'language': 'eng'})
    assert 'smoke test' in PdfReader(io.BytesIO(searchable)).pages[0].extract_text()
    request('/api/files/' + scanned['id'], method='DELETE')
    request('/api/files/' + image['id'], method='DELETE')

    with io.BytesIO() as fixture_zip:
        with ZipFile(fixture_zip, 'w') as archive:
            archive.writestr('readme.txt', 'Original archived text')
        archived = upload('fixture.zip', 'application/zip', fixture_zip.getvalue())
    recovered = run_conversion('extract-archive', archived, 'zip', {})
    with ZipFile(io.BytesIO(recovered)) as archive:
        assert archive.read('readme.txt') == b'Original archived text'
    request('/api/files/' + archived['id'], method='DELETE')

    with io.BytesIO() as wave:
        with wave_open(wave, 'wb') as synth:
            synth.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            synth.writeframes(b''.join(struct.pack('<h', int(math.sin(i * .1728) * 12000)) for i in range(3200)))
        audio = upload('fixture.wav', 'audio/wav', wave.getvalue())
    assert audio['format'] == 'wav' and 'flac' in audio['outputs'], audio
    flac = run_conversion('convert', audio, 'flac', {})
    assert flac[:4] == b'fLaC' and len(flac) > 40
    request('/api/files/' + audio['id'], method='DELETE')
    verify_office(catalog)

    print(f'Proxy health, {len(catalog)} catalog entries, four OCR packs, PNG-to-JPEG, English image and PDF OCR, searchable PDF, ZIP extraction, WAV-to-FLAC, file ownership and deletion passed.')


if __name__ == '__main__':
    main()
