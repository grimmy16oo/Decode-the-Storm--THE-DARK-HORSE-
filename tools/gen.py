"""Synthetic hidden-style scenario generator (local tuning only)."""
import random, math
def gen(seed):
    r=random.Random(seed*7919+13)
    typ=['valley','gale','cold','frontier','spoke','heavy','tightpads'][seed%7]
    nh=r.choice([3,3,4,5]) if typ!='frontier' else 3
    while 1:
        if typ=='frontier':
            H=[(r.randint(110,200),r.randint(200,350)),(r.randint(110,200),r.randint(650,800)),(r.randint(470,580),r.randint(400,600))]
        elif typ=='spoke':
            H=[(500,500)]+[(r.randint(120,880),r.randint(120,880)) for _ in range(nh-1)]
        else: H=[(r.randint(140,860),r.randint(140,860)) for _ in range(nh)]
        if all(math.dist(a,b)>300 for i,a in enumerate(H) for b in H[:i]): break
        if r.random()<.02: nh=max(3,nh-1)
    pads=[r.choice([2,3,3]) if typ in('valley','gale') else r.choice([1,1,2]) if typ=='tightpads' else r.choice([1,2,2,3]) for _ in H]
    hubs=[dict(id=f'H{i+1}',name=f'Hub{i+1}',x=float(x),y=float(y),charge_pads=p) for i,((x,y),p) in enumerate(zip(H,pads))]
    ws=r.uniform(8,20); wind=[];t=0
    while t<230:
        a=r.uniform(0,6.283);m=ws*r.uniform(.8,1.15);wind.append(dict(tick=t,vx=round(m*math.cos(a),1),vy=round(m*math.sin(a),1)));t+=r.randint(45,85)
    storms=[]
    for i in range(r.choice([1,1,2,2,3])):
        s=dict(id=f'S{i+1}',x=float(r.randint(300,700)),y=float(r.randint(250,750)),vx=round(r.choice([-1,1])*r.uniform(1.5,3.2),1),vy=round(r.choice([-1,1])*r.uniform(1.3,2.6),1),radius=float(r.randint(70,90)),surges=[])
        if r.random()<.6:
            st=r.randint(60,110);s['surges']=[dict(warn_tick=st-10,start_tick=st,end_tick=st+r.randint(40,55),surge_radius=s['radius']+r.randint(28,38))]
        storms.append(s)
    nfz=[]
    for i in range(r.choice([1,1,2,2,3])):
        st=r.randint(40,150);x,y=r.randint(300,720),r.randint(300,720);R=r.randint(70,90)
        if min(math.dist((x,y),h) for h in H)<R+30: continue
        nfz.append(dict(id=f'NFZ-{i+1}',x=float(x),y=float(y),radius=float(R),warn_tick=st-15,start_tick=st,end_tick=st+r.randint(55,70)))
    bo=[]
    nb={'valley':0,'gale':0}.get(typ,r.choice([1,1,2]))
    for i in range(nb):
        st=r.randint(35,170);bo.append(dict(id=f'BO-{i+1}',hub_id=hubs[r.randrange(len(hubs))]['id'],warn_tick=st-15,start_tick=st,end_tick=st+r.randint(38,50)))
    n=r.randint(145,205)
    pc={'cold':(.33,.62),'frontier':(.45,.8),'heavy':(.4,.75)}.get(typ,(.38,.78))
    def order(hidden=None):
        u=r.random();pr='STANDARD' if u<pc[0] else 'URGENT' if u<pc[1] else 'CRITICAL'
        if hidden: pr=r.choice(['CRITICAL','CRITICAL','URGENT','URGENT','STANDARD'])
        while 1:
            hi=r.choices(range(len(H)),[3 if (i==0 and typ=='spoke') else 1 for i in range(len(H))])[0]
            if typ=='frontier' and not hidden:
                hi=r.choices([0,1,2],[.48,.4,.12])[0]
                if hi<2 and r.random()<.55: x,y=r.uniform(690,945),r.uniform(130,870)
                else:
                    a=r.uniform(0,6.283);d=r.uniform(140,290);x,y=H[hi][0]+d*math.cos(a),H[hi][1]+d*math.sin(a)
            elif hidden:
                x,y=hidden['x']+r.uniform(-60,60),hidden['y']+r.uniform(-60,60);hi=min(range(len(H)),key=lambda i:math.dist(H[i],(x,y)))
            else:
                a=r.uniform(0,6.283);d=r.uniform(135,440)**1.0;d=min(d,r.uniform(135,440));x,y=H[hi][0]+d*math.cos(a),H[hi][1]+d*math.sin(a)
            x=min(955,max(45,x));y=min(955,max(45,y));D=math.dist(H[hi],(x,y))
            if D>=130 or hidden: break
        q=.62 if typ=='heavy' else .5 if typ!='cold' else .38
        w=r.uniform(1,4) if r.random()>q else r.choice([r.uniform(4.1,7.5),r.uniform(4.1,7.5),r.uniform(7.6,11.2)]) if typ!='heavy' else r.choice([r.uniform(4.1,7.5),r.uniform(7.6,12)])
        k=.85 if typ=='cold' else 1
        dl={'STANDARD':r.uniform(28,38)+D*.025,'URGENT':r.uniform(20,28)+D*.022,'CRITICAL':r.uniform(16,22)+D*.018}[pr]*k
        ex=r.uniform(20,32)
        rew={'STANDARD':r.uniform(80,110),'URGENT':r.uniform(98,140),'CRITICAL':r.uniform(125,175)}[pr]+D*.05
        per=pr!='STANDARD' and r.random()<({'cold':.73}.get(typ,.5))
        return dict(x=round(x,1),y=round(y,1),hub_id=hubs[hi]['id'],origin_hub_id=hubs[hi]['id'],weight=round(w,1),priority=pr,base_reward=round(rew,1),perishable=per,decay_rate=round(r.uniform(.02,.035),3) if per else 0.0),int(dl),int(ex)
    rz=[];hid=[]
    for i in range(0 if typ=='valley' else r.choice([1,1,2])):
        z=dict(id=f'R{i+1}',x=float(r.randint(120,880)),y=float(r.randint(120,880)),radius=float(r.randint(80,110)),active_tick=r.randint(20,40),expire_tick=r.randint(175,200));rz.append(z)
        for j in range(r.randint(6,10)):
            o,dl,ex=order(z);o.update(id=f'HO{len(hid)+1:03d}',recon_zone_id=z['id'],rel_deadline=dl+6,rel_expire=dl+ex+6);hid.append(o)
    sp=sorted([0]*4+[r.randint(0,205) for _ in range(n-len(hid)-4)])
    orders=[]
    for i,t in enumerate(sp):
        o,dl,ex=order();o.update(id=f'O{i+1:03d}',spawn_tick=t,deadline_tick=t+dl,expire_tick=t+dl+ex);orders.append(o)
    bud=r.choice([800,850,900,950,1000,1050])
    return dict(id=f'syn_{seed:02d}_{typ}',name='syn',biome='archipelago',seed=seed,max_ticks=240,fleet_budget=bud,max_fleet_size=14,default_fleet=[dict(drone_class='RUNNER',home_hub='H1')],hubs=hubs,storms=storms,wind_schedule=wind,no_fly_zones=nfz,hub_blackouts=bo,recon_zones=rz,orders=orders,hidden_orders=hid)
