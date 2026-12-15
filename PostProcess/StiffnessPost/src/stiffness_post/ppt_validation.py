"""PPT media relationships and targeted playback timing, without Office."""
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from .avi import verify_avi

P='http://schemas.openxmlformats.org/presentationml/2006/main'
A='http://schemas.openxmlformats.org/drawingml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
P14='http://schemas.microsoft.com/office/powerpoint/2010/main'
MEDIA='http://schemas.microsoft.com/office/2007/relationships/media'
NS={'p':P,'a':A,'p14':P14}


def relationships(archive,path):
    root=ET.fromstring(archive.read(path))
    rows=root.findall('{http://schemas.openxmlformats.org/package/2006/relationships}Relationship')
    values={row.get('Id'):row for row in rows}
    if None in values or len(values)!=len(rows):
        raise ValueError('PPT relationship IDs are missing or duplicated')
    return values


def target(base,relation,kind,prefix):
    if relation is None or relation.get('TargetMode') not in (None,'Internal') or relation.get('Type')!=kind:
        raise ValueError('PPT media/slide relationship is not valid and internal')
    value=relation.get('Target','')
    if not value or '\\' in value or ':' in value:
        raise ValueError('PPT relationship target is invalid')
    path=posixpath.normpath(value.lstrip('/') if value.startswith('/') else posixpath.join(posixpath.dirname(base),value))
    if not path.startswith(prefix):
        raise ValueError('PPT relationship escapes the expected part directory')
    return path


def verify_ppt(path,expected_animations,expected_slides):
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist()
        if len(names)!=len(set(names)) or archive.testzip() is not None:
            raise ValueError('Report ZIP integrity/unique-part check failed')
        slides={name for name in names if re.fullmatch(r'ppt/slides/slide[0-9]+\.xml',name)}
        if len(slides)!=expected_slides:
            raise ValueError('Report slide count differs from the template pipeline')
        root=ET.fromstring(archive.read('ppt/presentation.xml'))
        references=root.findall('p:sldIdLst/p:sldId',NS)
        relations=relationships(archive,'ppt/_rels/presentation.xml.rels')
        ordered=[target('ppt/presentation.xml',relations.get(row.get('{'+R+'}id')),R+'/slide','ppt/slides/') for row in references]
        if len(ordered)!=expected_slides or set(ordered)!=slides:
            raise ValueError('Presentation does not reference each expected slide exactly once')
        types=ET.fromstring(archive.read('[Content_Types].xml'))
        content_ns='{http://schemas.openxmlformats.org/package/2006/content-types}'
        defaults={row.get('Extension','').lower():row.get('ContentType','') for row in types.findall(content_ns+'Default')}
        overrides={row.get('PartName','').lstrip('/'):row.get('ContentType','') for row in types.findall(content_ns+'Override')}
        used=set()
        count=0
        for name in ordered:
            slide=ET.fromstring(archive.read(name))
            videos=slide.findall('.//a:videoFile',NS)
            if not videos:
                continue
            relpath=posixpath.dirname(name)+'/_rels/'+posixpath.basename(name)+'.rels'
            rels=relationships(archive,relpath)
            pictures=slide.findall('.//p:pic',NS)
            shape_ids=[node.get('id') for node in slide.findall('.//p:cNvPr',NS)]
            timing_ids=[node.get('id') for node in slide.findall('.//p:timing//p:cTn',NS)]
            if any(not value or not value.isdigit() for value in shape_ids+timing_ids) or len(shape_ids)!=len(set(shape_ids)) or len(timing_ids)!=len(set(timing_ids)):
                raise ValueError('PPT shape/timing IDs are missing or duplicated')
            found=0
            for picture in pictures:
                entries=picture.findall('.//a:videoFile',NS)
                if not entries:
                    continue
                shape=picture.find('.//p:cNvPr',NS)
                media=picture.findall('.//p14:media',NS)
                if len(entries)!=1 or shape is None or not shape.get('id') or len(media)!=1:
                    raise ValueError('Animation has no unique shape/media binding')
                video=entries[0]
                location=target(name,rels.get(video.get('{'+R+'}link')),R+'/video','ppt/media/')
                embedded=target(name,rels.get(media[0].get('{'+R+'}embed')),MEDIA,'ppt/media/')
                if location!=embedded or location in used or not location.lower().endswith('.avi'):
                    raise ValueError('Animation media binding is duplicated or inconsistent')
                content=overrides.get(location,defaults.get('avi',''))
                if not content.lower().startswith('video/'):
                    raise ValueError('AVI content type is missing or invalid')
                verify_avi(archive.read(location))
                bound=False
                for node in slide.findall('.//p:timing//p:video/p:cMediaNode',NS):
                    timing=node.find('p:cTn',NS)
                    shape_target=node.find('p:tgtEl/p:spTgt',NS)
                    if timing is not None and timing.get('id') and shape_target is not None and shape_target.get('spid')==shape.get('id'):
                        bound=True
                if not bound:
                    raise ValueError('Animation playback timing is not bound to its shape')
                used.add(location);found+=1
            if found!=len(videos):
                raise ValueError('Animation video has no picture binding')
            count+=found
        media={name for name in names if name.startswith('ppt/media/') and name.lower().endswith('.avi')}
        if count!=expected_animations or used!=media:
            raise ValueError('Expected embedded AVI media is missing, duplicated or unreferenced')
    return {'embedded_animations':count,'slide_count':len(slides),
            'playback_validation':'requires_manual_PowerPoint_check'}
