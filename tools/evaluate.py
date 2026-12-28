"""Local tuning tool (not submitted). From the project folder: py tools/evaluate.py bot.py --syn 14"""
import ast
import sys,json,glob,time,argparse,importlib.util,collections
from multiprocessing import Pool
import os;R=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));sys.path[:0]=[R,R+'/tools']
from skyfleet.engine import SimulationEngine
from gen import gen
def run(a):
    bot,key,sets=a
    s=json.load(open(key)) if isinstance(key,str) else gen(key)
    sp=importlib.util.spec_from_file_location('b',bot);m=importlib.util.module_from_spec(sp);sys.modules['b']=m;sp.loader.exec_module(m)
    for k,v in sets.items(): 
        assert hasattr(m,k),k
        setattr(m,k,v)
    C=m.SkyFleetController
    e=SimulationEngine(s,record_replay=False)
    d=C.__new__(C).select_fleet(e.get_init_config())
    e=SimulationEngine(s,record_replay=False,fleet_draft=d);c=C(e.get_init_config())
    t0=time.process_time();mx=0;st=collections.Counter();errs=[]
    for t in range(240):
        o=e.get_observation();t1=time.process_time();ac=c.decide(o);mx=max(mx,time.process_time()-t1)
        errs+=e.step(ac)
        for q in e.drones: st[q['status']]+=1
    r=e.get_score();return s['id'],r,time.process_time()-t0,mx,dict(st),e.fleet_summary,errs[:3]
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('bot');p.add_argument('--syn',type=int,default=0);p.add_argument('--off',type=int,default=0);p.add_argument('--nopub',action='store_true');p.add_argument('--set',default='');p.add_argument('-q',action='store_true')
    a=p.parse_args();sets={k:ast.literal_eval(v) for k,v in (x.split('=') for x in a.set.split(';') if x)}
    ks=[] if a.nopub else sorted(glob.glob(R+'/scenarios/*.json'))
    ks+=list(range(a.off,a.off+a.syn))
    with Pool(2) as P: res=P.map(run,[(a.bot,k,sets) for k in ks],chunksize=1)
    def agg(v): return .7*sum(v)/len(v)+.3*min(v) if v else 0
    if not a.q:
        for i,r,cpu,mx,st,f,er in res:
            c=r['components'];z=r['stats'];n=sum(st.values())
            print(f"{i:26s}{r['total_score']:7.1f} V{c['delivery_value']:6.1f} S{c['ontime_sla']:6.1f} E{c['energy_efficiency']:6.1f} F{c['fleet_safety']:6.1f} +{c['early_bonus']:4.1f} del {z['delivered_orders']}/{z['total_orders']} late{z['late_orders']} cr{z['crashed_drones']} nfz{z['nfz_violations']} inv{z['invalid_actions']} rec{z['recon_scanned']}/{z['recon_total']} cpu{cpu:5.1f} mx{mx*1000:4.0f}ms {f['SCOUT']}/{f['RUNNER']}/{f['HEAVY']}"," ".join(f"{k[:5]}{100*v//n}" for k,v in sorted(st.items())),er)
    pub=[x[1]['total_score'] for x in res if x[0].startswith('pub')];sy=[x[1]['total_score'] for x in res if x[0].startswith('syn')]
    print(a.set,f"PUB final {agg(pub):.1f} avg {sum(pub)/max(1,len(pub)):.1f} | SYN avg {sum(sy)/max(1,len(sy)):.2f} min {min(sy or [0]):.1f} | crashes {sum(x[1]['stats']['crashed_drones'] for x in res)} nfz {sum(x[1]['stats']['nfz_violations'] for x in res)} inv {sum(x[1]['stats']['invalid_actions'] for x in res)} cpu {max(x[2] for x in res):.1f}")
