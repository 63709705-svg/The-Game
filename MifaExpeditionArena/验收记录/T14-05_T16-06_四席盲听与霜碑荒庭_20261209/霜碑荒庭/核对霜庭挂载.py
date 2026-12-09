"""Check the actual PowerShell 5 map mount against a fresh ZIP and every native model dependency."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
PROJECT=next(p for p in HERE.parents if (p/'header.project').is_file())
sys.path.insert(0,str(PROJECT/'playtest_assets'))
from build_trial_package import build

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    with tempfile.TemporaryDirectory(prefix='MifaFrostMountAudit-') as directory:
        work=Path(directory)
        package=work/'trial.zip'
        count=build(package)
        with ZipFile(package) as bundle:bundle.extractall(work)
        project=work/PROJECT.name
        extra='frost_overlay_only_probe.txt'
        assert not (project/'maps/EntryMap'/extra).exists()
        (project/'playtest_assets/mp_002_scene'/extra).write_text('extra-map-file',encoding='ascii')
        shell=Path('C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe')
        subprocess.run([str(shell),'-NoProfile','-ExecutionPolicy','Bypass','-File',
                str(project/'playtest_assets/stage_frost.ps1'),'-ProjectRoot',str(project)],capture_output=True,check=True)
        staged=project/'.frost-room'
        assert (staged/'maps/EntryMap'/extra).read_text()=='extra-map-file'
        resources={}
        def check(ref,normal,mounted):
            assert ref.is_file() and normal.is_file() and mounted.is_file()
            sha=digest(ref)
            assert digest(normal)==sha==digest(mounted),(normal,mounted)
            resources[ref.relative_to(PROJECT).as_posix()]=sha
        for p in (PROJECT/'playtest_assets/mp_002_scene').iterdir():
            check(p,project/'playtest_assets/mp_002_scene'/p.name,staged/'maps/EntryMap'/p.name)
        registration='custom/CustomImportRepo.local/resource.repository'
        check(PROJECT/registration,project/registration,staged/registration)
        repo=(PROJECT/registration).parent
        entries={el.findtext('GUID'):el for el in ET.parse(repo/'resource.repository').findall('.//Items/Item')}
        ours=[e for e in entries.values() if e.findtext('Name','').startswith('Frost')]
        assert len(ours)==8
        heights={}
        depend=json.loads((staged/'maps/EntryMap/manualdependence.json').read_bytes())['editor_model']
        for e in ours:
            kind=e.findtext('Type');g=e.findtext('GUID');name=e.findtext('Name')
            directory=repo/kind/g[:2]/('{'+g+'}')
            for p in directory.iterdir():
                rel=p.relative_to(PROJECT)
                check(p,project/rel,staged/rel)
            if kind=='Mesh':
                ent=ET.parse(directory/'resource.xml').find('.//Entity')
                assert sum(int(x.text) for x in ent.findall('.//StreamSize'))==(directory/'resource.data').stat().st_size
                bounds=ent.find('BoundingBox').text.strip('()').split(',')
                heights[name]=[float(bounds[1]),float(bounds[4])]
            elif kind=='Model':
                assert [entries[d.text].findtext('Type') for d in e.findall('Deps')]==['Mesh','Material']
                key=int(e.findtext('Package').rsplit('/',1)[1])
                assert key in depend
                for family in ('model','editormodel','resmodel'):
                    rel=Path(f'editor_table/{family}/{key}.json')
                    check(PROJECT/rel,project/rel,staged/rel)
                data=json.loads((project/f'editor_table/resmodel/{key}.json').read_bytes())
                assert data['default_editor_id']==key
        assert set(depend)=={134298803,134298804,134298805}
        assert len(resources)==35,len(resources)
        report=dict(package_files=count,compared_files=len(resources),ps5=str(shell),
            overlay_only_copy=True,models=depend,mesh_local_height_m=heights,sha256=resources)
        (HERE/'PS5独立挂载与成品模型逐件核验.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        print('Verified',count,'ZIP members;',len(resources),'map/model files and one isolated overlay-only probe.')


if __name__=='__main__':main()
