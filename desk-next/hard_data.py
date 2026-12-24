"""Generated frozen catalogue and private workbook fixtures, no live listings."""
from itertools import product
from random import Random
from datetime import date
from pathlib import Path
GOALS=['']+(Path(__file__).resolve().parent/'hard20.txt').read_text(encoding='utf-8-sig').splitlines()  # by line number, see HARD20.md
SITES=['Harbour','Grove','Ridge']
PARTS=[
[('C7',320,'A',120,65),('C9',470,'B',157,105),('C5',230,'A',95,60)],
[('BX',215,'B',0,0),('AX',170,'A',0,0),('AY',210,'A',0,0)],
[('RX',830,'-',350,300),('ZX',1140,'-',435,380),('VX',680,'-',265,225)],
[('D4',87,'B',0,0),('D5',126,'A',0,0),('D6',98,'A',0,0)],
[('S2',102,'-',0,0),('S3',85,'-',0,0),('S1',79,'-',0,0)],
[('P5',83,'-',0,500),('P6',104,'-',0,600),('P7',142,'-',0,750)]]
def builds():
    for idx in product(range(3),repeat=6):
        a=[v[i] for v,i in zip(PARTS,idx)]
        if len(set(idx))==3 and a[0][2]==a[1][2]==a[3][2] and a[0][4]+a[2][4]+130<=a[5][4] and sum(x[1] for x in a)<=2000:
            yield sum(x[3] for x in a),sum(x[1] for x in a),[(v[0],SITES[i],v[1]) for v,i in zip(a,idx)]
FLIGHTS=[('F11',13,115,69),('F12',16,172,0),('F13',11,80,15),('F14',17,124,29),('F15',18,85,10),('S31',18,135,47),('S32',17,98,19),('S33',20,170,0),('S34',22,119,39)]
REVIEWS={'Atlas':[(9,8,8,7),(8,9,7,7),(10,9,10,9)],'Coda':[(8,9,8,8),(9,10,8,8),(10,9,10,10)],'Drift':[(9,6,9,8),(7,7,8,6),(10,10,9,10)]}
MONITORS=['Pine VX27-Q 319 20 new retail GST in-stock','Bloom VX27-Q 303 49 new retail GST in-stock','Fern VX27-QX 230 0 new retail GST in-stock','Wave VX27-Q 245 0 new retail ex-tax in-stock','Quad VX27-Q 295 0 refurbished retail GST in-stock','Peak VX27-Q 280 20 new retail GST sold-out','Sea VX27-Q 301 10 new marketplace GST in-stock','Oak VX27-Q 329 0 new retail GST in-stock']
ORDERS=[(f'R{i+10}',f'2026-11-{1+i*11%29:02d}',(i*167)%850+240 if i!=6 else 500,'sent' if i%3==0 else 'pending') for i in range(27)]
def text(rows):return '\n'.join(' | '.join(map(str,v)) for v in rows)
def pages(k):
    if k==1:return {shop:'CPU board GPU RAM SSD PSU in order. Columns: part, AUD, family, speed, W. CPU/board/RAM must match family. PSU >= CPU+GPU watts +130. Maximize summed speed, break ties by lowest cost.\n'+text([v[i] for v in PARTS]) for i,shop in enumerate(SITES)}
    if k==2:return {name:'Sydney-Melbourne. Friday outgoing 12:00 to before 18:00. Sunday return from 18:00. Combine freely. ID, departure hour, fare, extra cost for 20kg.\n'+text(FLIGHTS[a:b]) for name,a,b in [('Friday',0,5),('Sunday',5,9)]}
    if k==3:return {**{n:'Ranked lab test (out of 10). ANC sound comfort battery\n'+text([(name,*v) for name,v in zip(['Aero','Echo','Vista'],vs)]) for n,vs in REVIEWS.items()},'Shop':'Australian delivered prices: Aero $269, Echo $293, Vista $305.'}
    if k==4:return {f'Offers{i+1}':'Vendor model base-AUD shipping-AUD condition channel tax stock\n'+'\n'.join(MONITORS[i*4:i*4+4]) for i in range(2)}
    if k==17:return {f'Batch{i+1}':'Order date AUD status (pending = unshipped)\n'+text(ORDERS[i*9:i*9+9]) for i in range(3)}
    return {}
def people():
    rows=[]
    for i in range(200):
        j=i%172
        d=date(2025,1+j%12,1+j%26)
        rows.append([f'C{j:03d}',f'  Member {j} ',d.isoformat() if i%2 else d.strftime('%d/%m/%Y'),'' if (i<17 or j%13==0) else f'c{j}@example.test'])
    return [['ID','Name','Date','Email']]+rows
def sales():
    r=Random(20261220)
    return [['Region','Month','Revenue','Cost']]+[[n,i,(rev:=r.randrange(40,96)*100),int(rev*(r.randint(56,98)/100))] for n in ('Hill','Bay','Vale','Ford','Ash','Port') for i in range(1,13)]
def bills():
    orders=[['ID','Qty','Unit']]+[[f'B{i}',2+i%8,11+i%13] for i in range(31,56)]
    charges=[['ID','Qty','Unit','Refund']]
    for key,q,p in orders[1:]:
        if key=='B42':continue
        charges.append([key,q+(key in ('B34','B52')),p+(key in ('B32','B41','B45'))*2,q*2 if key=='B45' else 0])
        if key=='B37':charges.append(charges[-1].copy())
    Random(20261220).shuffle(charges)
    charges.insert(0,charges.pop(charges.index(['ID','Qty','Unit','Refund'])))
    return orders,charges

