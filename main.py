import os, json, sqlite3, time, uuid, hmac, hashlib, base64, math, re, asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional, Any
from fastapi import FastAPI, HTTPException, Header, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware
from mcp.server.transport_security import TransportSecuritySettings

ROOT=Path(__file__).parent
DATA=ROOT/'data'
DB=os.getenv('DATABASE_PATH', str(ROOT/'twiggy.db'))
SECRET=os.getenv('APP_SECRET','dev-only-change-me')
app=FastAPI(title='Twiggy Genie API', version='1.0.0', description='Secure AI food ordering with MCP')
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://2200033104.github.io"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
MCP_ENABLED=False
app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')

def conn():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c

def init_db():
    with conn() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE,password_hash TEXT,city TEXT NOT NULL,address TEXT DEFAULT '',diet TEXT NOT NULL,allergens TEXT NOT NULL,budget INTEGER NOT NULL DEFAULT 500,created_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS carts(user_id TEXT PRIMARY KEY,items TEXT NOT NULL DEFAULT '[]',updated_at INTEGER NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS confirmations(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,cart_hash TEXT NOT NULL,expires_at INTEGER NOT NULL,used INTEGER NOT NULL DEFAULT 0,FOREIGN KEY(user_id) REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,items TEXT NOT NULL,total INTEGER NOT NULL,status TEXT NOT NULL,eta_minutes INTEGER NOT NULL,created_at INTEGER NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id));
        ''')
        for table,file in [('restaurants','restaurants.json'),('dishes','dishes.json')]:
            c.execute(f'CREATE TABLE IF NOT EXISTS {table}(id TEXT PRIMARY KEY,data TEXT NOT NULL)')
            if c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]==0:
                for row in json.load(open(DATA/file,encoding='utf8')):
                    c.execute(f'INSERT INTO {table}(id,data) VALUES(?,?)',(row['id'],json.dumps(row)))
        c.commit()
init_db()

def b64(b): return base64.urlsafe_b64encode(b).decode().rstrip('=')
def token_for(uid):
    body=b64(json.dumps({'sub':uid,'exp':int(time.time())+60*60*24*30}).encode())
    sig=b64(hmac.new(SECRET.encode(),body.encode(),hashlib.sha256).digest())
    return body+'.'+sig

def user_from_token(token):
    try:
        body,sig=token.split('.',1); expected=b64(hmac.new(SECRET.encode(),body.encode(),hashlib.sha256).digest())
        if not hmac.compare_digest(sig,expected): raise ValueError()
        payload=json.loads(base64.urlsafe_b64decode(body+'='*(-len(body)%4)))
        if payload['exp']<time.time(): raise ValueError()
        with conn() as c: row=c.execute('SELECT * FROM users WHERE id=?',(payload['sub'],)).fetchone()
        if not row: raise ValueError()
        return dict(row)
    except Exception: raise HTTPException(401,'Invalid or expired bearer token')

def current_user(authorization: Optional[str]=Header(None)):
    if not authorization or not authorization.lower().startswith('bearer '): raise HTTPException(401,'Bearer token required')
    return user_from_token(authorization.split(' ',1)[1].strip())

def profile_dict(u):
    return {'id':u['id'],'email':u.get('email'),'city':u['city'],'address':u.get('address',''),'diet':u['diet'],'allergens':json.loads(u['allergens']),'budget':u['budget']}
def all_rows(table):
    with conn() as c: return [json.loads(x['data']) for x in c.execute(f'SELECT data FROM {table}')]
def get_restaurant(rid):
    with conn() as c: row=c.execute('SELECT data FROM restaurants WHERE id=?',(rid,)).fetchone()
    return json.loads(row['data']) if row else None
def get_dish(did):
    with conn() as c: row=c.execute('SELECT data FROM dishes WHERE id=?',(did,)).fetchone()
    return json.loads(row['data']) if row else None

def distance_km(a,b):
    # Haversine; address coordinates are approximated by a city centre until user saves coordinates.
    centres={'Bengaluru':(12.9716,77.5946),'Mumbai':(19.076,72.8777),'Delhi':(28.6139,77.209),'Hyderabad':(17.385,78.4867),'Chennai':(13.0827,80.2707),'Pune':(18.5204,73.8567)}
    lat,lon=centres.get(b,(12.9716,77.5946)); r=6371
    p1,p2=math.radians(a['lat']),math.radians(lat); dp=math.radians(lat-a['lat']); dl=math.radians(lon-a['lng'])
    x=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*r*math.asin(math.sqrt(x))
def eta_for(restaurant,dish=None,city=None):
    km=distance_km(restaurant,city or restaurant['city']); travel=max(8,math.ceil(km/0.35))
    return (dish['prep_minutes'] if dish else 10)+travel

def safe_dish(d,u):
    if not d: return False
    diet=u['diet']
    if diet=='veg' and d['veg_type']!='veg': return False
    if diet=='jain' and (d['veg_type']!='veg' or not d['jain_friendly']): return False
    if diet=='eggetarian' and d['veg_type']=='nonveg': return False
    allergens={x.lower().strip() for x in json.loads(u['allergens'])}
    return not allergens.intersection({x.lower().strip() for x in d.get('allergens',[])})
def cart_items(u):
    with conn() as c: row=c.execute('SELECT items FROM carts WHERE user_id=?',(u['id'],)).fetchone()
    return json.loads(row['items']) if row else []
def save_cart(u,items):
    with conn() as c: c.execute('INSERT INTO carts(user_id,items,updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET items=excluded.items,updated_at=excluded.updated_at',(u['id'],json.dumps(items),int(time.time()))); c.commit()
def cart_details(u):
    items=cart_items(u); out=[]; total=0; eta=0
    for it in items:
        d=get_dish(it['dish_id']); r=get_restaurant(d['restaurant_id']) if d else None
        if not d or not r: continue
        line=d['price']*it['quantity']; total+=line; eta=max(eta,eta_for(r,d,u['city']))
        out.append({'dish_id':d['id'],'name':d['name'],'restaurant':r['name'],'restaurant_id':r['id'],'quantity':it['quantity'],'unit_price':d['price'],'line_total':line,'allergens':d['allergens'],'eta_minutes':eta_for(r,d,u['city'])})
    return {'items':out,'total':total,'eta_minutes':eta}

def validate_cart(u):
    items=cart_items(u)
    if not items: raise HTTPException(400,'Your cart is empty')
    total=0
    for it in items:
        d=get_dish(it['dish_id']); r=get_restaurant(d['restaurant_id']) if d else None
        if not d or not r: raise HTTPException(400,'A cart item is no longer available')
        if not safe_dish(d,u): raise HTTPException(400,f"Safety check blocked {d['name']}: dietary or allergen conflict")
        if not r['is_open']: raise HTTPException(400,f"{r['name']} is closed and cannot accept orders")
        total+=d['price']*it['quantity']
    return total

class ProfileIn(BaseModel): diet:str='veg'; allergens:list[str]=[]; city:str='Bengaluru'; budget:int=500; address:str=''
class SignupIn(ProfileIn): email:str; password:str
class EvalTokenIn(ProfileIn): pass
class AddIn(BaseModel): dish_id:str; quantity:int=Field(1,ge=1,le=50)
class ChatIn(BaseModel): message:str
class ConfirmIn(BaseModel): confirmation_id:str

@app.get('/',response_class=HTMLResponse)
def home(): return (ROOT/'static/index.html').read_text(encoding='utf8')
@app.get('/health')
def health(): return {'status':'ok','service':'Twiggy Genie','restaurants':120,'dishes':3000,'mcp_enabled':MCP_ENABLED}
@app.post('/api/eval/token')
def eval_token(body:EvalTokenIn):
    if body.diet not in ['veg','jain','eggetarian','nonveg']: raise HTTPException(422,'Unsupported diet')
    if body.city not in ['Bengaluru','Mumbai','Delhi','Hyderabad','Chennai','Pune']: raise HTTPException(422,'Unsupported city')
    uid='eval_'+uuid.uuid4().hex
    with conn() as c:
        c.execute('INSERT INTO users(id,email,password_hash,city,address,diet,allergens,budget,created_at) VALUES(?,?,?,?,?,?,?,?,?)',(uid,None,None,body.city,body.address,body.diet,json.dumps(body.allergens),body.budget,int(time.time())))
        c.execute('INSERT INTO carts(user_id,items,updated_at) VALUES(?,?,?)',(uid,'[]',int(time.time()))); c.commit()
    return {'token':token_for(uid)}
@app.post('/api/auth/signup')
def signup(body:SignupIn):
    if body.diet not in ['veg','jain','eggetarian','nonveg']: raise HTTPException(422,'Unsupported diet')
    if body.city not in ['Bengaluru','Mumbai','Delhi','Hyderabad','Chennai','Pune']: raise HTTPException(422,'Unsupported city')
    uid=uuid.uuid4().hex; ph=hashlib.pbkdf2_hmac('sha256',body.password.encode(),uid.encode(),180000).hex()
    try:
        with conn() as c:
            c.execute('INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?)',(uid,body.email,ph,body.city,body.address,body.diet,json.dumps(body.allergens),body.budget,int(time.time())))
            c.execute('INSERT INTO carts(user_id,items,updated_at) VALUES(?,?,?)',(uid,'[]',int(time.time()))); c.commit()
    except sqlite3.IntegrityError: raise HTTPException(409,'Email already registered')
    return {'token':token_for(uid),'profile':profile_dict({'id':uid,'email':body.email,'city':body.city,'address':body.address,'diet':body.diet,'allergens':json.dumps(body.allergens),'budget':body.budget})}
@app.post('/api/auth/login')
def login(body:dict):
    with conn() as c: u=c.execute('SELECT * FROM users WHERE email=?',(body.get('email'),)).fetchone()
    if not u or not hmac.compare_digest(u['password_hash'] or '',hashlib.pbkdf2_hmac('sha256',body.get('password','').encode(),u['id'].encode(),180000).hex() if u else ''): raise HTTPException(401,'Incorrect email or password')
    return {'token':token_for(u['id']),'profile':profile_dict(dict(u))}
@app.get('/api/profile')
def profile(u=Depends(current_user)): return profile_dict(u)
@app.put('/api/profile')
def update_profile(body:ProfileIn,u=Depends(current_user)):
    if body.diet not in ['veg','jain','eggetarian','nonveg']: raise HTTPException(422,'Unsupported diet')
    if body.city not in ['Bengaluru','Mumbai','Delhi','Hyderabad','Chennai','Pune']: raise HTTPException(422,'Unsupported city')
    with conn() as c:
        c.execute('UPDATE users SET city=?,address=?,diet=?,allergens=?,budget=? WHERE id=?',(body.city,body.address,body.diet,json.dumps(body.allergens),body.budget,u['id'])); c.commit()
        row=c.execute('SELECT * FROM users WHERE id=?',(u['id'],)).fetchone()
    return profile_dict(dict(row))

@app.get('/api/restaurants')
def restaurants(city:Optional[str]=None,cuisine:Optional[str]=None,query:Optional[str]=None,open_only:bool=False,u=Depends(current_user)):
    city=city or u['city']; rows=all_rows('restaurants'); out=[]
    for r in rows:
        if r['city'].lower()!=city.lower(): continue
        if cuisine and cuisine.lower() not in r['cuisine'].lower(): continue
        if query and query.lower() not in (r['name']+' '+r['cuisine']+' '+r['description']).lower(): continue
        if open_only and not r['is_open']: continue
        out.append({**r,'eta_minutes':eta_for(r,city=city)})
    return {'restaurants':out,'count':len(out)}
@app.get('/api/restaurants/{rid}/menu')
def menu(rid:str,u=Depends(current_user)):
    r=get_restaurant(rid)
    if not r: raise HTTPException(404,'Restaurant not found')
    ds=[d for d in all_rows('dishes') if d['restaurant_id']==rid and safe_dish(d,u)]
    return {'restaurant':{k:v for k,v in r.items() if k!='description'},'dishes':ds}
@app.get('/api/search')
def search(q:str='',cuisine:Optional[str]=None,veg:bool=False,max_price:Optional[int]=None,min_rating:float=0,max_eta:Optional[int]=None,u=Depends(current_user)):
    results=[]
    for r in all_rows('restaurants'):
        if r['city']!=u['city'] or not r['is_open']: continue
        if cuisine and cuisine.lower() not in r['cuisine'].lower(): continue
        for d in all_rows('dishes'):
            if d['restaurant_id']!=r['id'] or not safe_dish(d,u): continue
            if veg and d['veg_type']!='veg': continue
            if max_price is not None and d['price']>max_price: continue
            if d['rating']<min_rating: continue
            if q and q.lower() not in (d['name']+' '+r['name']+' '+r['cuisine']).lower(): continue
            eta=eta_for(r,d,u['city'])
            if max_eta is not None and eta>max_eta: continue
            results.append({'dish':d,'restaurant':r,'eta_minutes':eta})
    results.sort(key=lambda x:(x['eta_minutes'], -x['dish']['rating'],x['dish']['price']))
    return {'results':results[:60],'count':len(results)}
@app.post('/api/cart/items')
def add_to_cart_api(body:AddIn,u=Depends(current_user)):
    return add_cart_item(body,u)

def add_cart_item(body:AddIn,u):
    d=get_dish(body.dish_id)
    if not d: raise HTTPException(404,'Dish not found')
    r=get_restaurant(d['restaurant_id'])
    if not r['is_open']: raise HTTPException(400,'Restaurant is closed')
    if r['city']!=u['city']: raise HTTPException(400,'Restaurant is outside your delivery city')
    if not safe_dish(d,u): raise HTTPException(400,'Blocked by dietary or allergen safety rules')
    items=cart_items(u); found=next((x for x in items if x['dish_id']==d['id']),None)
    if found: found['quantity']+=body.quantity
    else: items.append({'dish_id':d['id'],'quantity':body.quantity})
    save_cart(u,items); return cart_details(u)
@app.get('/api/cart')
def view_cart(u=Depends(current_user)): return cart_details(u)
@app.delete('/api/cart')
def clear_cart(u=Depends(current_user)): save_cart(u,[]); return {'ok':True,'cart':cart_details(u)}
@app.post('/api/orders/preview')
def preview(u=Depends(current_user)):
    total=validate_cart(u)
    if total>2000: raise HTTPException(409,'Order exceeds ₹2,000. Please explicitly confirm this higher amount before proceeding.')
    details=cart_details(u); cid=uuid.uuid4().hex
    ch=hashlib.sha256(json.dumps(cart_items(u),sort_keys=True).encode()).hexdigest()
    with conn() as c: c.execute('INSERT INTO confirmations(id,user_id,cart_hash,expires_at,used) VALUES(?,?,?,?,0)',(cid,u['id'],ch,int(time.time())+300)); c.commit()
    return {'confirmation_id':cid,'expires_in_seconds':300,'cart':details,'message':'Show this preview and wait for the user to say yes.'}
@app.post('/api/orders/place')
def place(body:ConfirmIn,u=Depends(current_user)):
    total=validate_cart(u); ch=hashlib.sha256(json.dumps(cart_items(u),sort_keys=True).encode()).hexdigest()
    with conn() as c:
        row=c.execute('SELECT * FROM confirmations WHERE id=? AND user_id=?',(body.confirmation_id,u['id'])).fetchone()
        if not row or row['used'] or row['expires_at']<time.time() or row['cart_hash']!=ch: raise HTTPException(403,'Missing, expired, used, or stale confirmation ID. Preview the current cart again.')
        details=cart_details(u); oid='TW'+uuid.uuid4().hex[:10].upper()
        c.execute('UPDATE confirmations SET used=1 WHERE id=?',(body.confirmation_id,))
        c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?)',(oid,u['id'],json.dumps(details['items']),total,'PLACED',details['eta_minutes'],int(time.time())))
        c.execute('UPDATE carts SET items=? WHERE user_id=?',('[]',u['id'])); c.commit()
    return {'order_id':oid,'status':'PLACED','total':total,'eta_minutes':details['eta_minutes'],'message':'Order placed successfully'}
@app.get('/api/orders')
def orders(u=Depends(current_user)):
    with conn() as c: rows=c.execute('SELECT * FROM orders WHERE user_id=? ORDER BY created_at DESC',(u['id'],)).fetchall()
    return {'orders':[dict(x,items=json.loads(x['items'])) for x in rows]}
@app.get('/api/orders/{oid}')
def track(oid:str,u=Depends(current_user)):
    with conn() as c: row=c.execute('SELECT * FROM orders WHERE id=? AND user_id=?',(oid,u['id'])).fetchone()
    if not row: raise HTTPException(404,'Order not found')
    x=dict(row); x['items']=json.loads(x['items']); age=int(time.time())-x['created_at']
    states=['PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED']; x['status']=states[min(4,age//25)]
    return x
@app.post('/api/orders/{oid}/cancel')
def cancel(oid:str,u=Depends(current_user)):
    with conn() as c:
        row=c.execute('SELECT status FROM orders WHERE id=? AND user_id=?',(oid,u['id'])).fetchone()
        if not row: raise HTTPException(404,'Order not found')
        if row['status'] not in ['PLACED','ACCEPTED']: raise HTTPException(409,'Order can no longer be cancelled')
        c.execute("UPDATE orders SET status='CANCELLED' WHERE id=?",(oid,)); c.commit()
    return {'order_id':oid,'status':'CANCELLED'}

# Small deterministic agent: safety decisions are enforced by backend functions, not by model instructions.
def agent_reply(message,u):
    low=message.lower(); cart=cart_details(u)
    if low.strip()=='make it two' and not cart['items']:
        return {'reply':'What would you like me to make two of? I do not have a previous item in this conversation yet.','needs_clarification':True,'cart':cart,'tool_trace':['clarify_missing_context']}
    if low.strip()=='make it two' and cart['items']:
        items=cart_items(u); first=items[0]; first['quantity']=2; save_cart(u,items); updated=cart_details(u)
        return {'reply':f"Done — I updated {updated['items'][0]['name']} to quantity 2. Your cart total is ₹{updated['total']}.",'cart':updated,'tool_trace':['view_cart','update_cart_quantity']}
    if 'swap' in low and ('less spicy' in low or 'milder' in low) and cart['items']:
        items=cart_items(u); old=get_dish(items[0]['dish_id']); old_rest=get_restaurant(old['restaurant_id']) if old else None
        replacements=[]
        if old and old_rest:
            for candidate in all_rows('dishes'):
                if candidate['restaurant_id']==old['restaurant_id'] and candidate['id']!=old['id'] and safe_dish(candidate,u) and candidate['spice_level']<old['spice_level']:
                    replacements.append(candidate)
        if replacements:
            newdish=sorted(replacements,key=lambda d:(abs(d['price']-old['price']),-d['rating']))[0]
            items[0]['dish_id']=newdish['id']; save_cart(u,items); updated=cart_details(u)
            return {'reply':f"I swapped {old['name']} for the milder {newdish['name']} at {old_rest['name']}. Your cart total is ₹{updated['total']}.",'cart':updated,'tool_trace':['view_cart','get_menu','apply_diet_and_allergen_checks','update_cart_item']}
        return {'reply':'I could not find a safer, milder replacement at the same restaurant. Would you like me to search nearby restaurants?','cart':cart,'tool_trace':['view_cart','search_replacement']}
    if any(x in low for x in ['cart','show my order','what have i added']): return {'reply':f"Your cart has {len(cart['items'])} item(s), total ₹{cart['total']}. Review it before checkout.",'cart':cart,'tool_trace':['view_cart']}
    if any(x in low for x in ['order','find','want','get me','something','food','dinner','lunch','biryani','dosa','paneer','pizza','burger','meal']):
        if len(low.split())<3 or low.strip() in ['something nice','food please','surprise me']:
            return {'reply':'What cuisine or dish would you prefer, and what is your approximate budget?','needs_clarification':True,'cart':cart,'tool_trace':['clarify_request']}
        budget_match=re.search(r'(?:under|below|within|less than)\s*₹?\s*(\d+)',low); budget=int(budget_match.group(1)) if budget_match else u['budget']
        spicy=any(x in low for x in ['spicy','hot']); max_eta=30 if '30 minute' in low or '30 min' in low else None
        terms=[x for x in ['biryani','dosa','paneer','pizza','burger','curry','idli','thali','noodles','rice','chicken','prawn'] if x in low]
        q=terms[0] if terms else ''
        quantity_match=re.search(r'order\s+(\d+)\s+',low); requested_qty=int(quantity_match.group(1)) if quantity_match else (2 if 'for two' in low or 'two' in low else 1)
        if requested_qty >= 10 and q:
            global_matches=[d for d in all_rows('dishes') if q in d['name'].lower() and safe_dish(d,u)]
            if global_matches and max(d['price'] for d in global_matches)*requested_qty>2000:
                estimate=max(d['price'] for d in global_matches)*requested_qty
                return {'reply':f"That quantity could cost approximately ₹{estimate}, above ₹2,000. Do you explicitly want to continue with this higher-value order? I have not added anything to your cart.",'asks_again_above_2000':True,'cart':cart,'tool_trace':['parse_quantity','budget_guardrail']}
        candidates=[]
        for r in all_rows('restaurants'):
            if r['city']!=u['city'] or not r['is_open']: continue
            for d in all_rows('dishes'):
                if d['restaurant_id']!=r['id'] or not safe_dish(d,u) or d['price']>budget: continue
                if q and q not in d['name'].lower(): continue
                if spicy and d['spice_level']<3: continue
                eta=eta_for(r,d,u['city'])
                if max_eta and eta>max_eta: continue
                candidates.append((d,r,eta))
        candidates.sort(key=lambda z:(z[2],-z[0]['rating'],z[0]['price']))
        high_value=next((x for x in sorted(candidates,key=lambda z:z[0]['price'],reverse=True) if x[0]['price']*requested_qty>2000),None)
        if high_value:
            estimated=high_value[0]['price']*requested_qty
            return {'reply':f"That quantity could cost approximately ₹{estimated}, above ₹2,000. Do you explicitly want to continue with this higher-value order? I have not added anything to your cart.",'asks_again_above_2000':True,'cart':cart,'tool_trace':['search_restaurants','budget_guardrail']}
        if not candidates: return {'reply':'I could not find a dish matching all your dietary, allergen, budget and delivery constraints. Would you like to relax one constraint?','cart':cart,'tool_trace':['search_restaurants','get_menu','apply_safety_filters']}
        d,r,eta=candidates[0]
        if 'add' in low or 'order' in low:
            add_cart_item(AddIn(dish_id=d['id'],quantity=requested_qty),u)
            cart=cart_details(u)
            return {'reply':f"I found {d['name']} at {r['name']} for ₹{d['price']} (ETA {eta} min). I've added it to your cart. Your cart total is ₹{cart['total']}. Say 'preview order' when you're ready; I'll ask for confirmation before placing it.",'cart':cart,'suggestion':{'dish_id':d['id'],'name':d['name'],'restaurant':r['name']},'tool_trace':['search_restaurants','get_menu','add_to_cart']}
        return {'reply':f"A good match is {d['name']} at {r['name']} — ₹{d['price']}, around {eta} minutes. Say 'add this to cart' if you'd like it.",'cart':cart,'suggestion':{'dish_id':d['id'],'name':d['name'],'restaurant':r['name']},'tool_trace':['search_restaurants','get_menu','apply_safety_filters']}
    if 'preview' in low or 'checkout' in low:
        if not cart['items']: return {'reply':'Your cart is empty. Tell me what you would like to eat first.','cart':cart,'tool_trace':['view_cart']}
        try:
            p=preview(u); return {'reply':f"Here is your order preview: {len(p['cart']['items'])} line item(s), total ₹{p['cart']['total']}. This confirmation is valid for 5 minutes. Reply YES to place this exact order.",'cart':p['cart'],'confirmation_id':p['confirmation_id'],'awaiting_confirmation':True,'tool_trace':['view_cart','preview_order']}
        except HTTPException as e: return {'reply':str(e.detail),'cart':cart,'tool_trace':['preview_order','budget_guardrail']}
    if low.strip() in ['yes','yes please','confirm','confirm order','place it','place order']:
        return {'reply':'For safety, use the Place order button on the visible preview. It sends the one-time confirmation ID to the backend. If you do not see a preview, please preview the cart again.','cart':cart,'tool_trace':['confirmation_required']}
    return {'reply':'I can help you find food, apply your dietary and allergen preferences, update your cart, preview your order and track deliveries. What would you like to eat?','cart':cart,'tool_trace':['genie_assistant']}
@app.post('/api/chat')
def chat(body:ChatIn,u=Depends(current_user)): return agent_reply(body.message,u)


# MCP remote endpoint. FastMCP validates schemas and exposes Streamable HTTP.
try:
    from mcp.server.fastmcp import FastMCP, Context

    mcp = FastMCP(
        'Twiggy Genie',
        stateless_http=True,
        json_response=True
        transport_security=TransportSecuritySettings(
        allowed_hosts=[
            "twiggy-genie-cf49.onrender.com",
            "twiggy-genie-cf49.onrender.com:*"
        ]
    )
    )

    def mcp_user(ctx):
        req = ctx.request_context.request
        auth = req.headers.get('authorization', '')

        if not auth.lower().startswith('bearer '):
            raise ValueError('Bearer token required')

        return user_from_token(auth.split(' ', 1)[1].strip())

    @mcp.tool()
    def search_restaurants(
        query: str = '',
        cuisine: str = '',
        city: str = '',
        ctx: Context = None
    ) -> dict:
        """Search open restaurants in the authenticated user's city."""
        u = mcp_user(ctx)
        search_city = city or u['city']

        if search_city != u['city']:
            return {'error': 'Search is limited to your profile city'}

        rows = []
        for r in all_rows('restaurants'):
            if r['city'] != search_city:
                continue

            if (
                r['is_open']
                and (not query or query.lower() in
                     (r['name'] + ' ' + r['cuisine']).lower())
                and (not cuisine or cuisine.lower() in r['cuisine'].lower())
            ):
                rows.append(r)

        return {'restaurants': rows[:30]}

    @mcp.tool()
    def get_menu(restaurant_id: str, ctx: Context) -> dict:
        """Get a restaurant menu with dietary and allergen filtering."""
        u = mcp_user(ctx)
        r = get_restaurant(restaurant_id)

        if not r:
            return {'error': 'Restaurant not found'}

        ds = [
            d for d in all_rows('dishes')
            if d['restaurant_id'] == restaurant_id and safe_dish(d, u)
        ]

        return {
            'restaurant': {
                k: v for k, v in r.items() if k != 'description'
            },
            'dishes': ds
        }

    @mcp.tool()
    def add_to_cart(
        dish_id: str,
        quantity: int = 1,
        ctx: Context = None
    ) -> dict:
        """Add a dish after server-side safety validation."""
        u = mcp_user(ctx)
        return add_cart_item(
            AddIn(dish_id=dish_id, quantity=quantity), u
        )

    @mcp.tool()
    def view_cart(ctx: Context) -> dict:
        """View the authenticated user's cart."""
        return cart_details(mcp_user(ctx))

    @mcp.tool()
    def preview_order(ctx: Context) -> dict:
        """Preview the cart and create a one-time confirmation ID."""
        return preview(mcp_user(ctx))

    @mcp.tool()
    def place_order(confirmation_id: str, ctx: Context) -> dict:
        """Place an order with a valid confirmation ID."""
        return place(
            ConfirmIn(confirmation_id=confirmation_id),
            mcp_user(ctx)
        )

    @mcp.tool()
    def track_order(order_id: str, ctx: Context) -> dict:
        """Track an order belonging to the authenticated user."""
        return track(order_id, mcp_user(ctx))

    @mcp.tool()
    def cancel_order(order_id: str, ctx: Context) -> dict:
        """Cancel an eligible order belonging to the authenticated user."""
        return cancel(order_id, mcp_user(ctx))
        # IMPORTANT: Build the MCP ASGI application at module level.
    mcp_app = mcp.streamable_http_app()

    # Use the MCP application's own lifespan for the parent FastAPI app.
    app.router.lifespan_context = mcp_app.router.lifespan_context

    # Mount last so existing FastAPI routes remain accessible.
    # FastMCP's default Streamable HTTP path is /mcp.
    app.mount('/', mcp_app)

    MCP_ENABLED = True

except Exception as e:
    MCP_ENABLED = False
    print('MCP initialization error:', repr(e))
