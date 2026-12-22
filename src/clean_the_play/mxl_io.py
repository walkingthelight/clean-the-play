"""Reading and writing compressed MusicXML (.mxl): the one place that knows how the score sits inside the zip.

An .mxl is a zip with META-INF/container.xml pointing at one score member. These helpers replace the copies of that
lookup and of the zip-writing that used to live in every stage.
"""
import os
import xml.etree.ElementTree as ET
import zipfile

XML_DECL = '<?xml version="1.0" encoding="UTF-8"?>\n'
DOCTYPE = ('<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
           '"http://www.musicxml.org/dtds/partwise.dtd">\n')
CONTAINER = (XML_DECL + '<container>\n  <rootfiles>\n'
             '    <rootfile full-path="{n}.musicxml" media-type="application/vnd.recordare.musicxml+xml"/>\n'
             '  </rootfiles>\n</container>\n')


def read_member(path):
    """(member name, raw bytes) of the score inside an .mxl."""
    with zipfile.ZipFile(path) as z:
        name = ET.fromstring(z.read('META-INF/container.xml')).find('.//rootfile').get('full-path')
        return name, z.read(name)


def read_root(path):
    """The score's root element."""
    return ET.fromstring(read_member(path)[1])


def mark_dynamic(part, mark):
    """Put a dynamic ('mf') at the start of a MusicXML part. A part with a dynamic in its first bar already is left as it is. Returns whether
    it was added."""
    m = part.find('measure')
    if m is None or m.find('.//dynamics') is not None:
        return False
    d = ET.Element('direction', placement='below')
    ET.SubElement(ET.SubElement(ET.SubElement(d, 'direction-type'), 'dynamics'), mark)
    if int(part.findtext('.//staves') or 1) > 1:
        ET.SubElement(d, 'staff').text = '1'
    at = m.find('attributes')
    m.insert(list(m).index(at) + 1 if at is not None else 0, d)
    return True


def strip_breaks(root):
    """Drop the system and page breaks a source export recorded (`<print new-system="yes">`). MuseScore imports each one as a fixed
    line or page break, which shows as a formatting mark on every system; without them it lays the score out itself. A <print> left
    with nothing in it is removed. Other layout in <print> (page or system margins) is kept."""
    for m in root.iter('measure'):
        for pr in m.findall('print'):
            for k in ('new-system', 'new-page'):
                pr.attrib.pop(k, None)
            if not pr.attrib and len(pr) == 0:
                m.remove(pr)


def reset_beams(root):
    """Format > Reset Beams, as far as a MusicXML file can: drop every stored <beam>, so MuseScore beams the score by its time-signature
    rules when it opens it. (The .mscz files get the same treatment in musescore.reset_beams.)"""
    for note in root.iter('note'):
        for b in note.findall('beam'):
            note.remove(b)


def score_text(root, indent=True):
    """The score as MusicXML text: declaration, DOCTYPE, the element (indented unless indent is False) and a final newline.
    Source line and page breaks are dropped (see strip_breaks) and beams are reset (see reset_beams)."""
    strip_breaks(root)
    reset_beams(root)
    if indent:
        ET.indent(root, space='  ')
    return XML_DECL + DOCTYPE + ET.tostring(root, encoding='unicode') + '\n'


def pack(path, stem, text):
    """Write `text` (the whole MusicXML document) as the one member of a new .mxl at `path`. A file already there with exactly this
    content is left alone, so its modification time still says when the music last changed (the audio step goes by it).
    Returns True when the file was written, False when it was already up to date."""
    data = text.encode('utf-8')
    if os.path.exists(path):
        try:
            if read_member(path) == (f"{stem}.musicxml", data):
                return False
        except (zipfile.BadZipFile, KeyError, OSError, ET.ParseError):
            pass
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('META-INF/container.xml', CONTAINER.format(n=stem))
        z.writestr(f"{stem}.musicxml", data)
    return True


def write_mxl(root, path, stem=None):
    """Write a score element to an .mxl; the member is named after the file unless `stem` is given. Returns whether it was written (see pack)."""
    return pack(path, stem or os.path.splitext(os.path.basename(path))[0], score_text(root))


def rewrite_member(src, dst, member, data):
    """Copy the .mxl `src` to `dst` with the bytes of one member replaced; every other member is copied as it is."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, data if item.filename == member else zin.read(item.filename))
