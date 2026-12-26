"""Independent client identities for host, guest and private history."""
import json, logging, os, tempfile
from fastapi.testclient import TestClient
logging.disable(logging.INFO)
tmp=tempfile.TemporaryDirectory()
os.environ.update(FAST_EVAL='1',TWIGGY_DB=tmp.name+'/social.sqlite')
from main import app
from commerce import transaction, D

def login(**kwargs):
    profile=dict(city='Bengaluru',diet='veg',budget=5000)
    profile.update(kwargs)
    return {'Authorization':'Bearer '+c.post('/api/eval/token',json=profile).json()['token']}

def post(path,data={},who=None,status=200):
    r=c.post('/api/'+path,json=data,headers=who or host)
    assert r.status_code==status,(path,r.status_code,r.text[:180])
    return r.json()

def chat(t):
    r=c.post('/api/chat',json={'text':t},headers=host)
    return ''.join(json.loads(line).get('delta','') for line in r.text.splitlines())

def cart():return post('tools/view_cart')

with TestClient(app) as c:
    host=login(address="Private Lane",allergens=['peanut'])
    guest=login(budget=600,allergens=['tree_nut'])
    other=login(diet='jain')
    assert "Reply yes" in chat("ek dosa 400 rupaye ke andar, bina moongfali")
    chat("cart khali kar do")
    assert not cart()['items']
    chat("add D0001")
    preview=post("tools/preview_order")["confirmation_id"]
    g=post("group",dict(action='start',restaurant_id='R001'))
    code=g['code']
    assert g['host'] and g['total']==343
    def group(action='read',who=guest,status=200,**extra):
        return post('group',dict(action=action,code=code,**extra),who,status)
    def add(who=guest,k='D0001',status=200,delta=1):
        return group('change',who,status,dish_id=k,delta=delta)
    assert post('tools/place_order',dict(confirmation_id=preview))['error']
    assert post("tools/preview_order")["error"]
    assert post("tools/add_to_cart",dict(dish_id="D0001"))["error"]
    assert 'Private Lane' not in json.dumps(group())
    assert not group()['host']
    group('finish',guest,403)
    group('close',guest,403)
    add(other,status=409)
    add(k="D0026",status=422)
    add(delta=-1,status=409)
    assert add()['total']==686
    add(status=409)
    assert group(who=host)['mine']=={'D0001':1}
    assert not post('tools/view_cart',who=guest)['items']
    assert add(delta=-1)['total']==343
    add()
    group("finish",host)
    group(status=404)
    assert cart()['total']==686
    assert "placed" not in chat("haan")
    assert "Reply yes" in chat("cart dikhao")
    assert "Order placed" in chat("haan ji")
    assert not c.get('/api/preferences',headers=host).json()
    assert 'PLACED' in chat("mera order kahan hai")
    assert "cancelled" in chat("order cancel kar do")
    chat("add D0001")
    chat("isko do kar do")
    assert cart()['total']==686
    assert 'Checkout stopped' in chat("order mat karo")
    chat("clear")
    for _ in range(2):
        chat("add D0001")
        chat("add D0003")
        assert len(cart()['items'])==2
        assert 'Order placed' in chat('haan')
    chat("add D0001")
    chat("yes")
    assert "Reply yes" in chat("mera roz wala order")
    assert len(cart()['items'])==2
    chat("clear")
    chat("pichla order repeat karo")
    assert len(cart()['items'])==1
    assert c.get('/api/preferences',headers=host).json()['times']==2
    assert not c.get('/api/preferences',headers=guest).json()
    chat("clear")
    chat("kuch chatpata 300 rupaye se kam, moongfali mat dalna")
    assert cart()["items"] and cart()["total"]<=300 and cart()["items"][0]["spice_level"]>=4
    chat("clear")
    code=post("group",dict(action='start',restaurant_id='R001'))['code']
    with transaction() as db: db.execute('UPDATE parties SET expires=0')
    group(status=404)
    print('PASS group privacy, permissions, caps, expiry, preview reset, Hinglish and frequent vs latest multi-line memory')
