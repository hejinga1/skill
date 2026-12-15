"""Minimal structural PPT/AVI fixtures; no Office or codec playback claim."""
import struct
from zipfile import ZipFile

P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
P14 = 'http://schemas.microsoft.com/office/powerpoint/2010/main'
MEDIA = 'http://schemas.microsoft.com/office/2007/relationships/media'
REL = 'http://schemas.openxmlformats.org/package/2006/relationships'


def chunk(tag, payload):
    return tag + struct.pack('<I',len(payload)) + payload + (b'\0' if len(payload)&1 else b'')


def avi():
    main = struct.pack('<14I',1000000,4,0,0,1,0,1,4,1,1,0,0,0,0)
    stream = bytearray(56);stream[:4]=b'vids'
    for offset,value in [(20,1),(24,1),(32,1)]:struct.pack_into('<I',stream,offset,value)
    bitmap = struct.pack('<IiiHHIIiiII',40,1,1,1,24,0,4,0,0,0,0)
    header = chunk(b'LIST',b'hdrl'+chunk(b'avih',main)+chunk(b'LIST',b'strl'+chunk(b'strh',bytes(stream))+chunk(b'strf',bitmap)))
    movie = chunk(b'LIST',b'movi'+chunk(b'00db',b'\0\0\0\0'))
    return chunk(b'RIFF',b'AVI '+header+movie)


def report(path, media=None, empty_timing=False, external=False, duplicate=False):
    media = avi() if media is None else media
    pictures=[];timing=[];relationships=[]
    for i in (1,2):
        target='view1.avi' if duplicate else 'view%d.avi'%i
        pictures.append('<p:pic><p:nvPicPr><p:cNvPr id="%d" name="view"/><p:cNvPicPr/><p:nvPr><a:videoFile r:link="v%d"/><p:extLst><p:ext uri="fixture"><p14:media r:embed="m%d"/></p:ext></p:extLst></p:nvPr></p:nvPicPr></p:pic>'%(i,i,i))
        timing.append('<p:video><p:cMediaNode><p:cTn id="%d" dur="media"/><p:tgtEl><p:spTgt spid="%d"/></p:tgtEl></p:cMediaNode></p:video>'%(10+i,i))
        mode=' TargetMode="External"' if external else ''
        relationships.append('<Relationship Id="v%d" Type="%s/video" Target="../media/%s"%s/><Relationship Id="m%d" Type="%s" Target="../media/%s"/>'%(i,R,target,mode,i,MEDIA,target))
    slide='<p:sld xmlns:p="%s" xmlns:a="%s" xmlns:r="%s" xmlns:p14="%s"><p:cSld><p:spTree>%s</p:spTree></p:cSld><p:timing>%s</p:timing></p:sld>'%(P,A,R,P14,''.join(pictures),'' if empty_timing else ''.join(timing))
    with ZipFile(path,'w') as z:
        for i in range(1,5):z.writestr('ppt/slides/slide%d.xml'%i,slide if i==3 else '<p:sld xmlns:p="%s"/>'%P)
        z.writestr('ppt/slides/_rels/slide3.xml.rels','<Relationships xmlns="%s">%s</Relationships>'%(REL,''.join(relationships)))
        z.writestr('ppt/media/view1.avi',media);z.writestr('ppt/media/view2.avi',media)
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="avi" ContentType="video/avi"/></Types>')
        ids=''.join('<p:sldId id="%d" r:id="s%d"/>'%(255+i,i) for i in range(1,5))
        z.writestr('ppt/presentation.xml','<p:presentation xmlns:p="%s" xmlns:r="%s"><p:sldIdLst>%s</p:sldIdLst></p:presentation>'%(P,R,ids))
        rels=''.join('<Relationship Id="s%d" Type="%s/slide" Target="slides/slide%d.xml"/>'%(i,R,i) for i in range(1,5))
        z.writestr('ppt/_rels/presentation.xml.rels','<Relationships xmlns="%s">%s</Relationships>'%(REL,rels))
