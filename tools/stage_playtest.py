"""Run the 48-station tour with adaptive memory and companion alarms together."""
import argparse
from pathlib import Path
from ecology_population import fields,require
from stage_tour import prepare,run as tour

SOCIAL='alarm'


def run(bench):
    bench.query('jepa memory adaptive')
    result=tour(bench)
    perf,=[fields(line) for line in bench.query('jepa performance') if line.startswith('profile=')]
    state,=[fields(line) for line in bench.query('jepa memory') if line.startswith('memory_mode=')]
    require(perf['social']==SOCIAL and state['memory_mode']=='adaptive',(state,perf))
    result.update(social=perf['social'],memory=state['memory_mode'])
    return result


if __name__=='__main__':
    import ecology_stages as stages
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jar',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--port',type=int,default=25592)
    args=parser.parse_args()
    stages.LAB.mkdir(exist_ok=True,parents=True)
    stages.run('playtest',args.jar,10201,args.output,'model',args.port)
