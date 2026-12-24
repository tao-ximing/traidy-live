"""Offline pointer surfaces. The policy sees only rendered pixels."""
import io,random,math
from PIL import Image,ImageDraw,ImageFont
from functools import lru_cache
@lru_cache(None)
def font(n):
    return ImageFont.truetype('segoeui.ttf',n*2)
class Board:
    def __init__(self,k):
        self.k=k
        self.r=random.Random(20261220+k)
        self.s={9:[-21,-3,-9,0,0,0,0,0,0,0,0,1],10:[[],[],0],11:[[240,915,410],0,False,False],12:[['A','B','C'],0,0,False,0,80],14:[[],0],15:[0,{},False],16:[{},0,False,None],19:[[],[]]}[k]
        self.handlers=[]
        self.arrivals=[(i,self.r.randrange(1,5),max(0,i-11)) for i in range(20)]
        self.r.shuffle(self.arrivals)
        self.targets=[(self.r.randrange(115,1165),self.r.randrange(170,630)) for _ in range(36)]
    def box(self,x,y,w,h,label='',color='#e3ebf7',fn=None,n=18):
        self.d.rounded_rectangle((2*x,2*y,2*(x+w),2*(y+h)),radius=9,fill=color,outline='#9badc0',width=2)
        self.text(x+w/2,y+h/2,label,n,'mm')
        if fn:self.handlers.append((x,y,x+w,y+h,fn))
    def text(self,x,y,t,n=20,anchor='lt'):
        self.d.text((x*2,y*2),str(t),font=font(n),fill='#17263c',anchor=anchor)
    def render(self,t):
        self.handlers=[]
        self.im=Image.new('RGB',(2560,1440),'#f6f8fc')
        self.d=ImageDraw.Draw(self.im)
        self.draw(t) if self.k<14 else self.workflow(t)
        out=io.BytesIO()
        self.im.resize((1920,1080)).resize((1280,720)).save(out,'PNG')
        return out.getvalue()
    def draw(self,t):
        s=self.s
        B,T=self.box,self.text
        def setval(i,v):s[i]=v
        def slide(x,y,w,i,lo,hi,step,unit):
            B(x,y,w,42,'','#cbd8e4',lambda a,b:setval(i,max(lo,min(hi,lo+step*round((a-x)/w*(hi-lo)/step)))))
            p=x+w*(s[i]-lo)/(hi-lo)
            B(p-7,y-5,14,52,'','#557db1')
            T(x+w+24,y+6,str(s[i])+unit,20)
            for q,value in [(0,lo),(.5,(lo+hi)/2),(1,hi)]:T(x+w*q,y+58,'%g'%value,16,'mm')
        if self.k==9:
            T(55,34,'Mixer   /   click a scale or drag the handle',26)
            for x,l in [(175,'Level (dB)'),(645,'Pan %  (left is negative)'),(1000,'Mute'),(1120,'Reverb')]:T(x,113,l)
            for j,l in enumerate(['Voice','Music','FX']):
                y=180+j*160
                T(50,y+9,str(j+1)+'   '+l)
                slide(180,y,320,j,-30,0,3,' dB')
                slide(640,y,250,j+3,-100,100,10,'%')
                for i,x in [(6+j,985),(9+j,1110)]:B(x,y,96,44,'ON' if s[i] else 'OFF','#78e1b3' if s[i] else '#d5deeb',lambda a,b,i=i:setval(i,1-s[i]))
        if self.k==10:
            nodes,edges,mode=s
            T(25,25,'Reference',26)
            T(660,25,'Canvas   /   drag labels onto grid. Link mode: drag source to destination.',17)
            for i,l in enumerate(['Start','Review','Ship','Hold','Link','Undo']):
                def pick(a,b,i=i):
                    if i==5:
                        if edges:edges.pop()
                        elif nodes:nodes.pop()
                    elif i==4:setval(2,4)
                    elif a>640 and b>150:
                        nodes[:]=[v for v in nodes if v[0]!=i]+[(i,a-640,b)]
                        setval(2,0)
                B(650+i*103,75,98,46,l,['#83d6aa','#ffd18a','#88c9ff','#ff9e98','#8f8df6' if mode==4 else '#ddddee','#eeeedd'][i],pick)
            for off,ns,es in [(0,self.reference(),[(0,1),(1,2),(1,3)]),(640,nodes,edges)]:
                B(12+off,150,610,550,'','#ffffff')
                for i in range(4):
                    for j in range(4):self.d.ellipse(((off+98+i*145)*2,400+j*290,(off+98+i*145)*2+6,406+j*290),fill='#bccce3')
                coords={i:(x+off,y) for i,x,y in ns}
                for a,b in es:
                    if a not in coords or b not in coords:continue
                    x,y=coords[a];u,v=coords[b]
                    self.d.line((x*2,y*2,u*2,v*2),fill='#22394d',width=5)
                    ang=math.atan2(v-y,u-x)
                    self.d.polygon([(x+u+25*math.cos(ang+z),y+v+25*math.sin(ang+z)) for z in (0,2.5,-2.5)],fill='#22394d')
                for i,(x,y) in coords.items():
                    def link(a,b,i=i):
                        if s[2]==4:
                            for j,u,v in nodes:
                                if abs(a-u-640)<=55 and abs(b-v)<=26 and j!=i:edges.append((i,j))
                    B(x-55,y-26,110,52,['Start','Review','Ship','Hold'][i],['#83d6aa','#ffd18a','#88c9ff','#ff9e98'][i],link if off else None)
        if self.k==11:
            T(38,30,'Layer studio     /     canvas width 1000',26)
            B(30,100,1000,550,'','#ffffff')
            for i in ([0,1,2] if s[2] else [1,0,2]):
                x=30+s[0][i];y=[250,300,495][i]
                if i==0:self.d.ellipse(((x-80)*2,(y-80)*2,(x+80)*2,(y+80)*2),fill='#ee4545')
                if i==1:B(x-100,y-55,200,110,'','#386ce3')
                if i==2:self.d.polygon([(2*x+160*math.sin(math.radians(s[1]+z)),2*y-160*math.cos(math.radians(s[1]+z))) for z in (0,120,240)],fill='#f4c630')
            T(1050,105,'Layers • top first')
            for j,i in enumerate([2,1,0] if s[2] else [2,0,1]):
                def center(a,b,i=i):s[0][i]=500
                T(1050,160+j*103,['Circle','Rectangle','Triangle'][i]+'   x='+str(s[0][i]))
                B(1050,190+j*103,195,43,'Center X',fn=center)
            B(1050,480,200,48,'Circle to back',fn=lambda a,b:setval(2,True))
            B(1050,543,200,48,f'Triangle +15° ({s[1]}°)',fn=lambda a,b:setval(1,(s[1]+15)%360))
            B(1050,606,200,48,'BG '+('locked' if s[3] else 'unlocked'),fn=lambda a,b:setval(3,not s[3]))
        if self.k==12:
            T(50,35,'Timeline   /   drag a clip onto another to insert before it',25)
            for i,c in enumerate(s[0]):
                def move(a,b,i=i):
                    j=int((a-65)//375)
                    if 0<=j<3 and 110<=b<=222 and i!=j:
                        target=s[0][j];v=s[0].pop(i);s[0].insert(s[0].index(target),v)
                B(65+i*375,110,365,112,c+('  9s' if c=='B' and s[3] else '  12s'),['#c7daff','#a1ecc5','#ffd7a7']['ABC'.index(c)],move,26)
            for y,label,i,hi,st in [(296,'B cut start',1,12,1),(400,'B cut end',2,12,1),(505,'First crossfade',4,4,1),(610,'Music',5,100,5)]:
                T(50,y+10,label);slide(250,y,630,i,0,hi,st,'s' if i!=5 else '%')
            B(1000,336,190,62,'Undo cut' if s[3] else 'Apply cut',fn=lambda a,b:setval(3,False if s[3] else [s[1],s[2]] if s[2]>s[1] else False))
    @staticmethod
    def reference():return [(0,245,200),(1,245,345),(2,100,635),(3,535,490)]
    def event(self,a,t):
        if self.k!=19:self.render(t)
        x,y=round(a.get('x',0)*1.28),round(a.get('y',0)*.72)
        u,v=(round(a['x2']*1.28),round(a['y2']*.72)) if a['op']=='drag' else (x,y)
        if self.k==19:
            i,green=self.frame(t)
            if i<36 and green and math.dist(self.targets[i],(x,y))<=52 and i not in self.s[0]:self.s[0].append(i)
            else:self.s[1].append([i,t,green])
            return
        for l,top,r,b,f in reversed(self.handlers):
            if l<=x<=r and top<=y<=b:
                f(u,v)
                break
    def score(self):
        s=self.s
        if self.k==9:return s==[-6,-18,-9,-30,0,0,0,0,1,1,0,0]
        if self.k==10:return len(s[0])==4 and sorted(s[1])==[(0,1),(1,2),(1,3)] and all(i==j and math.dist((x,y),(a,b))<=24 for (i,x,y),(j,a,b) in zip(sorted(s[0]),self.reference()))
        if self.k==11:return s==[[500]*3,45,True,True]
        if self.k==12:return s[0]==['C','A','B'] and s[3:]==[[4,7],1,40]
        if self.k==19:return dict(hits=len(s[0]),misses=36-len(s[0]),errors=len(s[1]),red=sum(not e[2] for e in s[1]),tiers=[sum(i//12==j for i in s[0]) for j in range(3)])
        return self.workflow_score()
    def frame(self,t):
        i=int(t*3/5)
        return i,i<36 and t-i*5/3<[1.48,.96,.52][min(i//12,2)] and i not in self.s[0]

    def workflow(self,t):
        B,T,s=self.box,self.text,self.s
        if self.k==19:
            i,green=self.frame(t)
            T(32,35,'Reaction test   /   '+str(round(t,1))+' s')
            if i<36:
                x,y=self.targets[i]
                self.d.ellipse((2*x-104,2*y-104,2*x+104,2*y+104),fill='#00b465' if green else '#e43449')
        if self.k==14:
            T(50,36,'Queue  /  click ticket to process  /  1 = urgent  •  lower ID = older      '+str(len(s[0]))+' / 20',25)
            avail=[x for x in self.arrivals if x[0] not in s[0] and x[2]<=len(s[0])]
            for j,(i,p,_) in enumerate(avail):
                def process(a,b,i=i):
                    if i!=min(avail,key=lambda v:(v[1],v[0]))[0]:s[1]+=1
                    s[0].append(i)
                B(64+(j%4)*290,132+j//4*143,255,94,f'#{100+i}     Priority {p}',fn=process)
        if self.k==15:
            T(45,35,'Application  /  Page '+str(s[0]+1),26)
            for j,(key,opts,v) in enumerate(FIELDS):T(45,100+j*47,key+':  '+opts[v],18)
            if s[0]<5:
                for j in range(2):
                    i=s[0]*2+j
                    if i==5 and s[1].get(4)!=1:continue
                    key,opts,v=FIELDS[i]
                    T(465,102+220*j,key)
                    for z,o in enumerate(opts):B(465+z*253,160+220*j,234,65,o,'#85dab4' if s[1].get(i)==z else '#d6e3f6',lambda a,b,i=i,z=z:s[1].update({i:z}))
                def advance(a,b):
                    if s[0]*2 in s[1] and (s[0]*2+1 in s[1] or s[0]==2 and s[1].get(4)!=1):s[0]+=1
                B(950,593,230,60,'Next',fn=advance)
            else:
                for j,(key,opts,v) in enumerate(FIELDS):T(480,100+j*45,key+':  '+(opts[s[1][j]] if j in s[1] else 'n/a'),18)
                B(940,592,220,60,'Submit','#ef9d92',lambda a,b:s.__setitem__(2,True))
            if s[0]:B(480,593,200,60,'Back',fn=lambda a,b:s.__setitem__(0,s[0]-1))
        if self.k==16:
            if s[3] and t>=s[3][0]:
                _,i,c=s[3];s[0][i]=c;s[3]=None
            T(45,30,'Drag each item to the matching bin.  Sorted: '+str(len(s[0]))+' / 12'+('    Updating…' if s[3] else ''),25)
            order=list(range(12))
            random.Random(len(s[0])+888).shuffle(order)
            for j,i in enumerate(order):
                def drop(a,b,i=i):
                    if s[3] or b<540 or b>664:return
                    c=int((a-55)//300)
                    if c not in range(4):return
                    s[1]+=1
                    if s[1] in (1,7):return
                    if s[1]==4:s[2]=True
                    if s[1] in (5,10):s[3]=[t+2,i,c]
                    else:s[0][i]=c
                B(55+j%4*300,105+j//4*120,268,85,f'Item {i+1}  /  {"ABCD"[(i*7+1)%4]}    '+('→ '+"ABCD"[s[0][i]] if i in s[0] else ''),'#a7dcca' if i in s[0] else '#e3ebf7',drop)
            for j,c in enumerate("ABCD"):B(55+j*300,540,275,124,'Bin '+c,'#f9d290')
            if s[2]:
                self.handlers=[]
                B(320,193,650,260,'Sync notice: Check the new order.','#ffffff')
                B(543,354,180,56,'Dismiss',fn=lambda a,b:s.__setitem__(2,False))
    def workflow_score(self):
        s=self.s
        if self.k==14:return len(s[0])==20 and not s[1]
        if self.k==15:return s[0]==5 and not s[2] and all(s[1].get(i)==v for i,(_,_,v) in enumerate(FIELDS))
        if self.k==16:return s[0]=={i:(i*7+1)%4 for i in range(12)} and not any(s[2:])
FIELDS=[('Title',['Dr','Ms','Mr'],1),('Region',['NSW','VIC','ACT'],2),('Birth date',['05/12/1994','12/05/1994','12/05/1995'],1),('Tax status',['Exempt','Visitor','Resident'],2),('Dependent',['No','Yes','Unknown'],1),('Relationship',['Child','Parent','Other'],0),('Plan',['Core','Plus','Max'],2),('Billing',['Monthly','Annual','Weekly'],0),('Contact',['SMS','Mail','Email'],2),('Start',['2027-02-10','2027-10-02','2026-10-02'],1)]



