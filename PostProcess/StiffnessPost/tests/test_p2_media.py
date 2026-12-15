"""PPT relationships/timing and AVI completeness, without playback."""
import pytest
from stiffness_post.reporting import verify_ppt
from stiffness_post.avi import verify_avi
from ppt_fixture import report, avi


def test_complete_avi_fixture_has_video_frames():
    assert verify_avi(avi())['video_frames']==1


@pytest.mark.parametrize('data',[b'RIFF\x04\0\0\0AVI ',b'',b'not-video'])
def test_empty_or_fake_avi_is_rejected(data):
    with pytest.raises(ValueError):verify_avi(data)


@pytest.mark.parametrize('kind',['header_only','truncated','empty_timing','external','duplicate'])
def test_report_rejects_incomplete_or_unbound_media(tmp_path,kind):
    path=tmp_path/'report.pptx'
    kwargs={}
    if kind=='header_only':kwargs['media']=b'RIFF\x04\0\0\0AVI '
    elif kind=='truncated':kwargs['media']=avi()[:-2]
    else:kwargs[{'empty_timing':'empty_timing','external':'external','duplicate':'duplicate'}[kind]]=True
    report(path,**kwargs)
    with pytest.raises(ValueError):verify_ppt(path,2,4)


def test_complete_report_still_requires_manual_playback(tmp_path):
    path=tmp_path/'report.pptx';report(path)
    result=verify_ppt(path,2,4)
    assert result['embedded_animations']==2
    assert result['playback_validation']=='requires_manual_PowerPoint_check'


@pytest.mark.parametrize('mutation',['wrong_shape','wrong_media','wrong_type','duplicate_shape'])
def test_report_rejects_bad_bindings_and_types(tmp_path,mutation):
    from zipfile import ZipFile
    path=tmp_path/'report.pptx';report(path)
    with ZipFile(path) as z:parts={name:z.read(name) for name in z.namelist()}
    slide='ppt/slides/slide3.xml'
    rels='ppt/slides/_rels/slide3.xml.rels'
    if mutation=='wrong_shape':parts[slide]=parts[slide].replace(b'spid="1"',b'spid="99"')
    elif mutation=='wrong_media':parts[rels]=parts[rels].replace(b'Id="m1"',b'Id="missing"')
    elif mutation=='wrong_type':parts['[Content_Types].xml']=parts['[Content_Types].xml'].replace(b'video/avi',b'text/plain')
    else:parts[slide]=parts[slide].replace(b'id="2" name="view"',b'id="1" name="view"')
    with ZipFile(path,'w') as z:
        for name,data in parts.items():z.writestr(name,data)
    with pytest.raises(ValueError):verify_ppt(path,2,4)

