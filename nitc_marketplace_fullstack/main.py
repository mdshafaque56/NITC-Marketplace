import os, secrets, base64, hmac, hashlib, json, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import FastAPI, Depends, HTTPException, Request, Response, UploadFile, File, Form
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import create_engine, String, Integer, Float, DateTime, ForeignKey, Text, Boolean, select, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, Session, sessionmaker
from pwdlib import PasswordHash
from jose import jwt, JWTError

BASE_DIR=os.path.dirname(__file__)
DB=os.getenv('DATABASE_URL','sqlite:///./nitc.db').replace('postgres://','postgresql+psycopg://',1)
if DB.startswith('postgresql://'): DB=DB.replace('postgresql://','postgresql+psycopg://',1)
engine=create_engine(DB,connect_args={'check_same_thread':False} if DB.startswith('sqlite') else {},pool_pre_ping=True)
SessionLocal=sessionmaker(engine,expire_on_commit=False)
SECRET=os.getenv('SECRET_KEY',secrets.token_urlsafe(32)); COOKIE_SECURE=os.getenv('COOKIE_SECURE','false').lower()=='true'
ADMIN_EMAIL=os.getenv('ADMIN_EMAIL','admin@nitcmarketplace.com').lower(); ADMIN_PASSWORD=os.getenv('ADMIN_PASSWORD','ChangeMeNow123!')
password_hash=PasswordHash.recommended()
BREVO_API_KEY=os.getenv('BREVO_API_KEY','').strip()
BREVO_FROM_EMAIL=os.getenv('BREVO_FROM_EMAIL','').strip()
BREVO_FROM_NAME=os.getenv('BREVO_FROM_NAME','NITC MarketSpace').strip()
OTP_TTL_MINUTES=5
OTP_RESEND_SECONDS=60

class Base(DeclarativeBase): pass
class User(Base):
    __tablename__='users'; id:Mapped[int]=mapped_column(primary_key=True); name:Mapped[str]=mapped_column(String(80)); email:Mapped[str]=mapped_column(String(160),unique=True,index=True); phone:Mapped[str]=mapped_column(String(20)); password:Mapped[str]=mapped_column(String(255)); role:Mapped[str]=mapped_column(String(20),default='buyer'); created_at:Mapped[datetime]=mapped_column(DateTime,default=datetime.utcnow)
class Product(Base):
    __tablename__='products'; id:Mapped[int]=mapped_column(primary_key=True); seller_id:Mapped[int]=mapped_column(ForeignKey('users.id')); title:Mapped[str]=mapped_column(String(100)); category:Mapped[str]=mapped_column(String(50),index=True); subcategory:Mapped[str]=mapped_column(String(60),index=True); condition:Mapped[str]=mapped_column(String(20)); price:Mapped[float]=mapped_column(Float); description:Mapped[str]=mapped_column(Text); image_data:Mapped[Optional[str]]=mapped_column(Text,nullable=True); featured:Mapped[bool]=mapped_column(Boolean,default=False); active:Mapped[bool]=mapped_column(Boolean,default=True); approved:Mapped[bool]=mapped_column(Boolean,default=False,index=True); quantity:Mapped[int]=mapped_column(Integer,default=1); created_at:Mapped[datetime]=mapped_column(DateTime,default=datetime.utcnow); seller:Mapped[User]=relationship()
class Order(Base):
    __tablename__='orders'; id:Mapped[int]=mapped_column(primary_key=True); product_id:Mapped[int]=mapped_column(ForeignKey('products.id')); buyer_id:Mapped[int]=mapped_column(ForeignKey('users.id')); seller_id:Mapped[int]=mapped_column(ForeignKey('users.id')); quantity:Mapped[int]=mapped_column(Integer,default=1); unit_price:Mapped[float]=mapped_column(Float,default=0); amount:Mapped[float]=mapped_column(Float); platform_fee:Mapped[float]=mapped_column(Float,default=0); payment_method:Mapped[str]=mapped_column(String(20),default='UPI'); payment_status:Mapped[str]=mapped_column(String(20),default='Pending'); status:Mapped[str]=mapped_column(String(20),default='Pending'); stock_restored:Mapped[bool]=mapped_column(Boolean,default=False); created_at:Mapped[datetime]=mapped_column(DateTime,default=datetime.utcnow); updated_at:Mapped[datetime]=mapped_column(DateTime,default=datetime.utcnow); product:Mapped[Product]=relationship(); buyer:Mapped[User]=relationship(foreign_keys=[buyer_id]); seller:Mapped[User]=relationship(foreign_keys=[seller_id])
class PendingRegistration(Base):
    __tablename__='pending_registrations'
    id:Mapped[int]=mapped_column(primary_key=True)
    email:Mapped[str]=mapped_column(String(160),unique=True,index=True)
    name:Mapped[str]=mapped_column(String(80))
    phone:Mapped[str]=mapped_column(String(20))
    password:Mapped[str]=mapped_column(String(255))
    role:Mapped[str]=mapped_column(String(20),default='buyer')
    otp_hash:Mapped[str]=mapped_column(String(64))
    attempts:Mapped[int]=mapped_column(Integer,default=0)
    expires_at:Mapped[datetime]=mapped_column(DateTime)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=datetime.utcnow)

Base.metadata.create_all(engine)
app=FastAPI(title='NITC MarketSpace',version='1.1.0')
CATEGORIES={'Night Cravings':['Chocolate','Chips','Juices'],'Engineering Stuffs':['A4 Sheets','Mini Drafter','Old Electronic Stuffs','Stationaries'],'Second-hand Stuffs':['Pillow','Mats','Mattresses','Suitcases']}
def db():
    s=SessionLocal()
    try: yield s
    finally: s.close()
def token_for(u): return jwt.encode({'sub':str(u.id),'role':u.role,'exp':datetime.now(timezone.utc)+timedelta(days=7)},SECRET,algorithm='HS256')
def current(request:Request,s:Session=Depends(db)):
    token=request.cookies.get('nitc_session')
    if not token: raise HTTPException(401,'Please log in')
    try: uid=int(jwt.decode(token,SECRET,algorithms=['HS256'])['sub'])
    except (JWTError,ValueError,KeyError): raise HTTPException(401,'Session expired')
    u=s.get(User,uid)
    if not u: raise HTTPException(401,'User not found')
    return u
def admin(u:User=Depends(current)):
    if u.role!='admin': raise HTTPException(403,'Admin only')
    return u
def seller(u:User=Depends(current)):
    if u.role not in ('seller','admin'): raise HTTPException(403,'Seller account required')
    return u
def user_json(u): return {'id':u.id,'name':u.name,'email':u.email,'phone':u.phone,'role':u.role}
def product_json(p): return {'id':p.id,'title':p.title,'category':p.category,'subcategory':p.subcategory,'condition':p.condition,'price':p.price,'description':p.description,'image_data':p.image_data,'featured':p.featured,'approved':p.approved,'active':p.active,'quantity':p.quantity,'sold_out':p.quantity<=0,'seller_id':p.seller_id,'seller_name':p.seller.name,'created_at':p.created_at.isoformat()}
def order_json(o): return {'id':o.id,'product_id':o.product_id,'product_title':o.product.title,'quantity':o.quantity,'unit_price':o.unit_price,'amount':o.amount,'platform_fee':o.platform_fee,'payment_method':o.payment_method,'payment_status':o.payment_status,'status':o.status,'buyer_id':o.buyer_id,'buyer_name':o.buyer.name,'buyer_phone':o.buyer.phone,'seller_id':o.seller_id,'seller_name':o.seller.name,'seller_phone':o.seller.phone,'created_at':o.created_at.isoformat()}
class Register(BaseModel): name:str=Field(min_length=2,max_length=80); email:EmailStr; phone:str=Field(min_length=8,max_length=20); password:str=Field(min_length=10,max_length=128); role:str=Field(default='buyer',pattern='^(buyer|seller)$')
class VerifyRegistration(BaseModel): email:EmailStr; otp:str=Field(min_length=6,max_length=6,pattern='^[0-9]{6}$')
class Login(BaseModel): email:EmailStr; password:str
class OrderCreate(BaseModel): product_id:int; quantity:int=Field(ge=1,le=99); payment_method:str=Field(pattern='^(UPI|Cash)$')
class StatusUpdate(BaseModel): status:Optional[str]=None; payment_status:Optional[str]=None
class ApprovalUpdate(BaseModel): approved:bool
@app.on_event('startup')
def seed():
    with SessionLocal() as s:
        a=s.scalar(select(User).where(User.email==ADMIN_EMAIL))
        if not a: a=User(name='NITC Admin',email=ADMIN_EMAIL,phone='Campus Office',password=password_hash.hash(ADMIN_PASSWORD),role='admin'); s.add(a); s.commit(); s.refresh(a)
        demo=s.scalar(select(User).where(User.email=='demo.seller@nitc.local'))
        if not demo: demo=User(name='Campus Demo Store',email='demo.seller@nitc.local',phone='+91 90000 00000',password=password_hash.hash(secrets.token_urlsafe(24)),role='seller'); s.add(demo); s.commit(); s.refresh(demo)
        if not s.scalar(select(func.count()).select_from(Product)):
            data=[('Midnight Dairy Milk','Night Cravings','Chocolate','New',55,18,'Sealed chocolate bar for instant late-night cravings.'),('Hazelnut Choco Bites','Night Cravings','Chocolate','New',90,12,'Crunchy bite-sized chocolates, sealed and ready for pickup.'),('Masala Potato Chips','Night Cravings','Chips','New',30,25,'Fresh sealed pack with a bold masala crunch.'),('Party Snack Combo','Night Cravings','Chips','New',75,10,'Two sealed snack packs for group study sessions.'),('Mango Juice Duo','Night Cravings','Juices','New',60,14,'Two chilled mango juice packs, collect near hostel gate.'),('A4 Assignment Pack','Engineering Stuffs','A4 Sheets','New',85,20,'One hundred clean A4 sheets for submissions and lab work.'),('Precision Mini Drafter','Engineering Stuffs','Mini Drafter','Like New',450,2,'Smooth drafting tool with scale, lightly used and accurate.'),('Arduino Parts Bundle','Engineering Stuffs','Old Electronic Stuffs','Used',650,3,'Assorted sensors, jumper wires and reusable electronics.'),('Exam Stationery Kit','Engineering Stuffs','Stationaries','New',120,16,'Pens, pencils, eraser, ruler and highlighter in one set.'),('Soft Hostel Pillow','Second-hand Stuffs','Pillow','Like New',250,4,'Clean soft pillow with washable cover, gently used.'),('Foldable Floor Mat','Second-hand Stuffs','Mats','Used',300,2,'Easy-to-carry floor mat suitable for hostel rooms.'),('Travel Suitcase 55L','Second-hand Stuffs','Suitcases','Like New',1200,1,'Spacious wheeled suitcase with working zip and handle.')]
            for title,cat,sub,cond,price,qty,desc in data: s.add(Product(seller_id=demo.id,title=title,category=cat,subcategory=sub,condition=cond,price=price,quantity=qty,description=desc,approved=True,featured=title in {'Midnight Dairy Milk','A4 Assignment Pack','Travel Suitcase 55L'}))
            s.commit()
@app.get('/api/health')
def health(): return {'ok':True}
@app.get('/api/config')
def config(): return {'categories':CATEGORIES,'fee_percent':2,'image_recommendation':'1200 x 900 px, 4:3 ratio, centered product, plain background, JPG/PNG/WebP under 1.5 MB'}
def otp_digest(email:str,otp:str)->str:
    return hmac.new(SECRET.encode(),f'{email.lower()}:{otp}'.encode(),hashlib.sha256).hexdigest()

def send_otp_email(to_email:str,otp:str):
    if not BREVO_API_KEY or not BREVO_FROM_EMAIL:
        raise HTTPException(503,'Email service is not configured. BREVO_API_KEY and BREVO_FROM_EMAIL are required.')
    payload={
        'sender':{'name':BREVO_FROM_NAME,'email':BREVO_FROM_EMAIL},
        'to':[{'email':to_email}],
        'subject':'Your NITC MarketSpace verification code',
        'textContent':f'Welcome to NITC MarketSpace.\n\nYour verification code is: {otp}\n\nThis code expires in {OTP_TTL_MINUTES} minutes. Do not share this code with anyone.\n\nIf you did not request this code, ignore this email.'
    }
    request=urllib.request.Request(
        'https://api.brevo.com/v3/smtp/email',
        data=json.dumps(payload).encode('utf-8'),
        headers={'accept':'application/json','api-key':BREVO_API_KEY,'content-type':'application/json'},
        method='POST'
    )
    try:
        with urllib.request.urlopen(request,timeout=20) as response:
            if response.status not in (200,201,202):
                raise HTTPException(502,'Email provider rejected the verification email.')
    except urllib.error.HTTPError as exc:
        try:
            detail=json.loads(exc.read().decode('utf-8')).get('message','Brevo rejected the email request')
        except Exception:
            detail='Brevo rejected the email request'
        raise HTTPException(502,f'Email delivery failed: {detail}')
    except urllib.error.URLError:
        raise HTTPException(502,'Unable to reach the email provider. Please try again shortly.')

@app.post('/api/auth/register/request')
def request_registration_otp(data:Register,s:Session=Depends(db)):
    email=data.email.lower()
    if s.scalar(select(User).where(User.email==email)): raise HTTPException(409,'Email already registered')
    pending=s.scalar(select(PendingRegistration).where(PendingRegistration.email==email))
    now=datetime.utcnow()
    if pending and (now-pending.created_at).total_seconds()<OTP_RESEND_SECONDS:
        wait=OTP_RESEND_SECONDS-int((now-pending.created_at).total_seconds())
        raise HTTPException(429,f'Please wait {wait} seconds before requesting another code')
    otp=f'{secrets.randbelow(1_000_000):06d}'
    send_otp_email(email,otp)
    if pending: s.delete(pending); s.flush()
    pending=PendingRegistration(email=email,name=data.name.strip(),phone=data.phone.strip(),password=password_hash.hash(data.password),role=data.role,otp_hash=otp_digest(email,otp),expires_at=now+timedelta(minutes=OTP_TTL_MINUTES))
    s.add(pending); s.commit()
    return {'ok':True,'message':'Verification code sent','expires_in':OTP_TTL_MINUTES*60}

@app.post('/api/auth/register/verify')
def verify_registration_otp(data:VerifyRegistration,response:Response,s:Session=Depends(db)):
    email=data.email.lower(); pending=s.scalar(select(PendingRegistration).where(PendingRegistration.email==email))
    if not pending: raise HTTPException(400,'No active verification request. Please request a new code.')
    if datetime.utcnow()>pending.expires_at:
        s.delete(pending); s.commit(); raise HTTPException(400,'Verification code expired. Please request a new code.')
    if pending.attempts>=5:
        s.delete(pending); s.commit(); raise HTTPException(429,'Too many incorrect attempts. Please request a new code.')
    if not hmac.compare_digest(pending.otp_hash,otp_digest(email,data.otp)):
        pending.attempts+=1; s.commit(); raise HTTPException(400,f'Incorrect code. {5-pending.attempts} attempt(s) remaining.')
    if s.scalar(select(User).where(User.email==email)):
        s.delete(pending); s.commit(); raise HTTPException(409,'Email already registered')
    u=User(name=pending.name,email=email,phone=pending.phone,password=pending.password,role=pending.role)
    s.add(u); s.delete(pending); s.commit(); s.refresh(u)
    response.set_cookie('nitc_session',token_for(u),httponly=True,secure=COOKIE_SECURE,samesite='strict',max_age=604800)
    return user_json(u)

@app.post('/api/auth/login')
def login(data:Login,response:Response,s:Session=Depends(db)):
    u=s.scalar(select(User).where(User.email==data.email.lower()))
    if not u or not password_hash.verify(data.password,u.password): raise HTTPException(401,'Invalid email or password')
    response.set_cookie('nitc_session',token_for(u),httponly=True,secure=COOKIE_SECURE,samesite='strict',max_age=604800); return user_json(u)
@app.post('/api/auth/logout')
def logout(response:Response): response.delete_cookie('nitc_session'); return {'ok':True}
@app.get('/api/auth/me')
def me(u:User=Depends(current)): return user_json(u)
@app.get('/api/products')
def products(q:str='',category:str='',subcategory:str='',condition:str='',sort:str='new',s:Session=Depends(db)):
    stmt=select(Product).where(Product.active==True,Product.approved==True)
    if q: stmt=stmt.where((Product.title.ilike(f'%{q}%'))|(Product.description.ilike(f'%{q}%')))
    if category: stmt=stmt.where(Product.category==category)
    if subcategory: stmt=stmt.where(Product.subcategory==subcategory)
    if condition: stmt=stmt.where(Product.condition==condition)
    stmt=stmt.order_by(Product.featured.desc(),Product.price.asc() if sort=='low' else Product.price.desc() if sort=='high' else Product.created_at.desc())
    return [product_json(p) for p in s.scalars(stmt).all()]
@app.get('/api/products/mine')
def my_products(u:User=Depends(seller),s:Session=Depends(db)): return [product_json(p) for p in s.scalars(select(Product).where(Product.seller_id==u.id,Product.active==True).order_by(Product.created_at.desc())).all()]
@app.post('/api/products')
async def create_product(title:str=Form(...),category:str=Form(...),subcategory:str=Form(...),condition:str=Form(...),price:float=Form(...),quantity:int=Form(...),description:str=Form(...),featured:bool=Form(False),image:UploadFile|None=File(None),u:User=Depends(seller),s:Session=Depends(db)):
    if category not in CATEGORIES or subcategory not in CATEGORIES[category]: raise HTTPException(422,'Invalid category selection')
    if condition not in ['New','Like New','Used'] or price<=0 or price>100000 or quantity<1 or quantity>999: raise HTTPException(422,'Invalid listing values')
    image_data=None
    if image and image.filename:
        raw=await image.read()
        if len(raw)>1_500_000: raise HTTPException(413,'Image must be under 1.5 MB')
        if image.content_type not in ['image/jpeg','image/png','image/webp']: raise HTTPException(415,'JPG, PNG or WebP only')
        image_data=f'data:{image.content_type};base64,'+base64.b64encode(raw).decode()
    p=Product(seller_id=u.id,title=title.strip(),category=category,subcategory=subcategory,condition=condition,price=price,quantity=quantity,description=description.strip(),image_data=image_data,featured=featured,approved=False)
    s.add(p); s.commit(); s.refresh(p); return product_json(p)
@app.patch('/api/admin/products/{pid}/approval')
def approve_product(pid:int,data:ApprovalUpdate,_:User=Depends(admin),s:Session=Depends(db)):
    p=s.get(Product,pid)
    if not p or not p.active: raise HTTPException(404,'Listing not found')
    p.approved=data.approved; s.commit(); return product_json(p)
@app.delete('/api/products/{pid}')
def delete_product(pid:int,u:User=Depends(current),s:Session=Depends(db)):
    p=s.get(Product,pid)
    if not p or (p.seller_id!=u.id and u.role!='admin'): raise HTTPException(404,'Listing not found')
    p.active=False; s.commit(); return {'ok':True}
@app.post('/api/orders')
def create_order(data:OrderCreate,u:User=Depends(current),s:Session=Depends(db)):
    p=s.scalar(select(Product).where(Product.id==data.product_id).with_for_update())
    if not p or not p.active or not p.approved: raise HTTPException(404,'Product unavailable')
    if p.seller_id==u.id: raise HTTPException(400,'You cannot order your own item')
    if p.quantity<=0: raise HTTPException(409,'Product is sold out')
    if data.quantity>p.quantity: raise HTTPException(409,f'Only {p.quantity} item(s) available')
    duplicate=s.scalar(select(Order).where(Order.product_id==p.id,Order.buyer_id==u.id,Order.status.in_(['Pending','Confirmed'])))
    if duplicate: raise HTTPException(409,'You already have an active order')
    p.quantity-=data.quantity; amount=round(p.price*data.quantity,2); o=Order(product_id=p.id,buyer_id=u.id,seller_id=p.seller_id,quantity=data.quantity,unit_price=p.price,amount=amount,platform_fee=round(amount*.02,2),payment_method=data.payment_method); s.add(o); s.commit(); s.refresh(o); return order_json(o)
@app.get('/api/orders/mine')
def mine(u:User=Depends(current),s:Session=Depends(db)): return {'purchases':[order_json(o) for o in s.scalars(select(Order).where(Order.buyer_id==u.id).order_by(Order.created_at.desc())).all()],'sales':[order_json(o) for o in s.scalars(select(Order).where(Order.seller_id==u.id).order_by(Order.created_at.desc())).all()]}
@app.patch('/api/orders/{oid}')
def update_order(oid:int,data:StatusUpdate,u:User=Depends(current),s:Session=Depends(db)):
    o=s.get(Order,oid)
    if not o: raise HTTPException(404,'Order not found')
    is_seller=u.id==o.seller_id or u.role=='admin'; is_buyer=u.id==o.buyer_id
    if data.status:
        if data.status not in ['Pending','Confirmed','Completed','Cancelled']: raise HTTPException(422,'Invalid status')
        if not is_seller and not (is_buyer and data.status=='Cancelled'): raise HTTPException(403,'Not authorized')
        if data.status=='Cancelled' and o.status!='Cancelled' and not o.stock_restored: o.product.quantity+=o.quantity; o.stock_restored=True
        o.status=data.status
    if data.payment_status:
        if data.payment_status not in ['Pending','Paid','Failed','Refunded'] or not is_seller: raise HTTPException(403,'Seller/admin only')
        o.payment_status=data.payment_status
    o.updated_at=datetime.utcnow(); s.commit(); return order_json(o)
@app.get('/api/admin/overview')
def overview(_:User=Depends(admin),s:Session=Depends(db)):
    orders=s.scalars(select(Order).order_by(Order.created_at.desc())).all(); products=s.scalars(select(Product).order_by(Product.created_at.desc())).all()
    return {'metrics':{'users':s.scalar(select(func.count()).select_from(User)),'products':sum(p.active and p.approved for p in products),'pending_approval':sum(p.active and not p.approved for p in products),'orders':len(orders),'gross_value':sum(o.amount for o in orders if o.status!='Cancelled'),'potential_fees':sum(o.platform_fee for o in orders if o.status=='Completed')},'orders':[order_json(o) for o in orders],'products':[product_json(p) for p in products if p.active]}
app.mount('/static',StaticFiles(directory=os.path.join(BASE_DIR,'static')),name='static')
@app.get('/')
def root(): return FileResponse(os.path.join(BASE_DIR,'static','index.html'),headers={'Cache-Control':'no-store, no-cache, must-revalidate, max-age=0'})
