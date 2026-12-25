"""Made-up customers, sales and bills for the Excel tasks."""
from random import Random
from datetime import date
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

