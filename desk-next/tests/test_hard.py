from hard_visual import Board,FIELDS
def test_timing():
    b=Board(19)
    for i in range(36):
        t=i*5/3+.1
        assert b.frame(t)==(i,True)
        x,y=b.targets[i]
        b.event(dict(op='click',x=x/1.28,y=y/.72),t)
        assert b.frame(t)==(i,False)
    assert b.score()['hits']==36
def test_reference():
    def act(x,y,u=None,v=None):
        b.event(dict(op='click' if u==None else 'drag',x=round(x/1.28),y=round(y/.72),x2=round((u or x)/1.28),y2=round((v or y)/.72)),0)
    b=Board(9)
    for x,y in [(436,200),(308,360),(727,200),(1020,524),(1150,200),(1150,524)]:act(x,y)
    assert b.score(),b.s
    b=Board(10)
    for i,x,y in b.reference():act(690+103*i,92,x+640,y)
    act(1100,92)
    for a,c in [(0,1),(1,2),(1,3)]:
        _,x,y=b.reference()[a]
        _,u,v=b.reference()[c]
        act(x+640,y,u+640,v)
    assert b.score(),b.s
    b=Board(11)
    for y in (205,310,410,500,565,565,565,626):act(1140,y)
    assert b.score(),b.s
    b=Board(12)
    for x,y in [(460,315),(618,423),(1090,361),(408,528),(502,630)]:act(x,y)
    act(935,142,145,140)
    assert b.score(),b.s
    b=Board(15)
    for i,(_,_,v) in enumerate(FIELDS):
        act(511+253*v,185+220*(i%2))
        if i%2:act(1010,620)
    assert b.score()
    b=Board(14)
    for j in range(20):
        q=[x for x in b.arrivals if x[0] not in b.s[0] and x[2]<=j]
        i=q.index(min(q,key=lambda v:(v[1],v[0])))
        act(148+(i%4)*290,155+i//4*143)
    assert b.score()

