import os, secrets, base64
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
SECRET=os.getenv('SECRET_KEY',secrets.token_urlsafe(32))
COOKIE_SECURE=os.getenv('COOKIE_SECURE','false').lower()=='true'
ADMIN_EMAIL=os.getenv('ADMIN_EMAIL','admin@nitc.local').lower()
ADMIN_PASSWORD=os.getenv('ADMIN_PASSWORD','ChangeMeNow123!')
password_hash=PasswordHash.recommended()

class Base(DeclarativeBase): pass
class User(Base):
    __tablename__='users'
    id:Mapped[int]=mapped_column(primary_key=True)
    name:Mapped[str]=mapped_column(String(80))
    email:Mapped[str]=mapped_column(String(160),unique=True,index=True)
    phone:Mapped[str]=mapped_column(String(20))
    password:Mapped[str]=mapped_column(String(255))
    role:Mapped[str]=mapped_column(String(20),default='user')
    created_at:Mapped[datetime]=mapped_column(DateTime,default=datetime.utcnow)
class Product(Base):
    __tablename__='products'
    id:Mapped[int]=mapped_column(primary_key=True)
    seller_id:Mapped[int]=mapped_column(ForeignKey('users.id'))
    title:Mapped[str]=mapped_column(String(100))
    category:Mapped[str]=mapped_column(String(50),index=True)
    subcategory:Mapped[str]=mapped_column(String(60),index=True)
    condition:Mapped[str]=mapped_column(String(20))
    price:Mapped[float]=mapped_column(Float)
    description:Mapped[str]=mapped_column(Text)
    image_data:Mapped[Optional[str]]=mapped_column(Text,nullable=True)
    featured:Mapped[bool]=mapped_column(Boolean,default=False)
    active:Mapped[bool]=mapped_column(Boolean,default=True)
    created_at:Mapped[datetime]=mapped_column(DateTime,default=datetime.utcnow)
    seller:Mapped[User]=relationship()
class Order(Base):
    __tablename__='orders'
    id:Mapped[int]=mapped_column(primary_key=True)
    product_id:Mapped[int]=mapped_column(ForeignKey('products.id'))
    buyer_id:Mapped[int]=mapped_column(ForeignKey('users.id'))
    seller_id:Mapped[int]=mapped_column(ForeignKey('users.id'))
    amount:Mapped[float]=mapped_column(Float)
    platform_fee:Mapped[float]=mapped_column(Float,default=0)
    payment_method:Mapped[str]=mapped_column(String(20),default='UPI')
    payment_status:Mapped[str]=mapped_column(String(20),default='Pending')
    status:Mapped[str]=mapped_column(String(20),default='Pending')
    created_at:Mapped[datetime]=mapped_column(DateTime,default=datetime.utcnow)
    updated_at:Mapped[datetime]=mapped_column(DateTime,default=datetime.utcnow)
    product:Mapped[Product]=relationship()
    buyer:Mapped[User]=relationship(foreign_keys=[buyer_id])
    seller:Mapped[User]=relationship(foreign_keys=[seller_id])

Base.metadata.create_all(engine)
app=FastAPI(title='NITC Marketplace',version='1.0.0')

CATEGORIES={
 'Night Cravings':['Chocolate','Chips','Juices'],
 'Engineering Stuffs':['A4 Sheets','Mini Drafter','Old Electronic Stuffs','Stationaries'],
 'Second-hand Stuffs':['Pillow','Mats','Mattresses','Suitcases']
}

def db():
    s=SessionLocal()
    try: yield s
    finally: s.close()

def token_for(u:User):
    return jwt.encode({'sub':str(u.id),'role':u.role,'exp':datetime.now(timezone.utc)+timedelta(days=7)},SECRET,algorithm='HS256')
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

def user_json(u): return {'id':u.id,'name':u.name,'email':u.email,'phone':u.phone,'role':u.role}
def product_json(p): return {'id':p.id,'title':p.title,'category':p.category,'subcategory':p.subcategory,'condition':p.condition,'price':p.price,'description':p.description,'image_data':p.image_data,'featured':p.featured,'seller_id':p.seller_id,'seller_name':p.seller.name,'created_at':p.created_at.isoformat()}
def order_json(o): return {'id':o.id,'product_id':o.product_id,'product_title':o.product.title,'amount':o.amount,'platform_fee':o.platform_fee,'payment_method':o.payment_method,'payment_status':o.payment_status,'status':o.status,'buyer_id':o.buyer_id,'buyer_name':o.buyer.name,'buyer_phone':o.buyer.phone,'seller_id':o.seller_id,'seller_name':o.seller.name,'seller_phone':o.seller.phone,'created_at':o.created_at.isoformat()}

class Register(BaseModel):
    name:str=Field(min_length=2,max_length=80); email:EmailStr; phone:str=Field(min_length=8,max_length=20); password:str=Field(min_length=10,max_length=128)
class Login(BaseModel): email:EmailStr; password:str
class OrderCreate(BaseModel): product_id:int; payment_method:str=Field(pattern='^(UPI|Cash)$')
class StatusUpdate(BaseModel): status:Optional[str]=None; payment_status:Optional[str]=None

@app.on_event('startup')
def seed_admin():
    with SessionLocal() as s:
        if not s.scalar(select(User).where(User.email==ADMIN_EMAIL)):
            s.add(User(name='NITC Admin',email=ADMIN_EMAIL,phone='Campus Office',password=password_hash.hash(ADMIN_PASSWORD),role='admin')); s.commit()

@app.get('/api/health')
def health(): return {'ok':True}
@app.get('/api/config')
def config(): return {'categories':CATEGORIES,'fee_percent':2}
@app.post('/api/auth/register')
def register(data:Register,response:Response,s:Session=Depends(db)):
    email=data.email.lower()
    if s.scalar(select(User).where(User.email==email)): raise HTTPException(409,'Email already registered')
    u=User(name=data.name.strip(),email=email,phone=data.phone.strip(),password=password_hash.hash(data.password)); s.add(u); s.commit(); s.refresh(u)
    response.set_cookie('nitc_session',token_for(u),httponly=True,secure=COOKIE_SECURE,samesite='strict',max_age=604800)
    return user_json(u)
@app.post('/api/auth/login')
def login(data:Login,response:Response,s:Session=Depends(db)):
    u=s.scalar(select(User).where(User.email==data.email.lower()))
    if not u or not password_hash.verify(data.password,u.password): raise HTTPException(401,'Invalid email or password')
    response.set_cookie('nitc_session',token_for(u),httponly=True,secure=COOKIE_SECURE,samesite='strict',max_age=604800)
    return user_json(u)
@app.post('/api/auth/logout')
def logout(response:Response): response.delete_cookie('nitc_session'); return {'ok':True}
@app.get('/api/auth/me')
def me(u:User=Depends(current)): return user_json(u)

@app.get('/api/products')
def products(q:str='',category:str='',subcategory:str='',condition:str='',sort:str='new',s:Session=Depends(db)):
    stmt=select(Product).where(Product.active==True)
    if q: stmt=stmt.where((Product.title.ilike(f'%{q}%'))|(Product.description.ilike(f'%{q}%')))
    if category: stmt=stmt.where(Product.category==category)
    if subcategory: stmt=stmt.where(Product.subcategory==subcategory)
    if condition: stmt=stmt.where(Product.condition==condition)
    stmt=stmt.order_by(Product.featured.desc(), Product.price.asc() if sort=='low' else Product.price.desc() if sort=='high' else Product.created_at.desc())
    return [product_json(p) for p in s.scalars(stmt).all()]
@app.post('/api/products')
async def create_product(title:str=Form(...),category:str=Form(...),subcategory:str=Form(...),condition:str=Form(...),price:float=Form(...),description:str=Form(...),featured:bool=Form(False),image:UploadFile|None=File(None),u:User=Depends(current),s:Session=Depends(db)):
    if category not in CATEGORIES or subcategory not in CATEGORIES[category]: raise HTTPException(422,'Invalid category selection')
    if condition not in ['New','Like New','Used']: raise HTTPException(422,'Invalid condition')
    if price<=0 or price>100000: raise HTTPException(422,'Invalid price')
    image_data=None
    if image and image.filename:
        raw=await image.read()
        if len(raw)>1_500_000: raise HTTPException(413,'Image must be under 1.5 MB')
        if image.content_type not in ['image/jpeg','image/png','image/webp']: raise HTTPException(415,'JPG, PNG or WebP only')
        image_data=f'data:{image.content_type};base64,'+base64.b64encode(raw).decode()
    p=Product(seller_id=u.id,title=title.strip(),category=category,subcategory=subcategory,condition=condition,price=price,description=description.strip(),image_data=image_data,featured=featured)
    s.add(p); s.commit(); s.refresh(p); return product_json(p)
@app.delete('/api/products/{pid}')
def delete_product(pid:int,u:User=Depends(current),s:Session=Depends(db)):
    p=s.get(Product,pid)
    if not p or (p.seller_id!=u.id and u.role!='admin'): raise HTTPException(404,'Listing not found')
    p.active=False; s.commit(); return {'ok':True}

@app.post('/api/orders')
def create_order(data:OrderCreate,u:User=Depends(current),s:Session=Depends(db)):
    p=s.get(Product,data.product_id)
    if not p or not p.active: raise HTTPException(404,'Product unavailable')
    if p.seller_id==u.id: raise HTTPException(400,'You cannot order your own item')
    duplicate=s.scalar(select(Order).where(Order.product_id==p.id,Order.buyer_id==u.id,Order.status.in_(['Pending','Confirmed'])))
    if duplicate: raise HTTPException(409,'You already have an active order')
    fee=round(p.price*.02,2)
    o=Order(product_id=p.id,buyer_id=u.id,seller_id=p.seller_id,amount=p.price,platform_fee=fee,payment_method=data.payment_method)
    s.add(o); s.commit(); s.refresh(o); return order_json(o)
@app.get('/api/orders/mine')
def mine(u:User=Depends(current),s:Session=Depends(db)):
    return {'purchases':[order_json(o) for o in s.scalars(select(Order).where(Order.buyer_id==u.id).order_by(Order.created_at.desc())).all()], 'sales':[order_json(o) for o in s.scalars(select(Order).where(Order.seller_id==u.id).order_by(Order.created_at.desc())).all()]}
@app.patch('/api/orders/{oid}')
def update_order(oid:int,data:StatusUpdate,u:User=Depends(current),s:Session=Depends(db)):
    o=s.get(Order,oid)
    if not o: raise HTTPException(404,'Order not found')
    is_seller=u.id==o.seller_id or u.role=='admin'; is_buyer=u.id==o.buyer_id
    if data.status:
        if data.status not in ['Pending','Confirmed','Completed','Cancelled']: raise HTTPException(422,'Invalid status')
        if not is_seller and not (is_buyer and data.status=='Cancelled'): raise HTTPException(403,'Not authorized')
        o.status=data.status
    if data.payment_status:
        if data.payment_status not in ['Pending','Paid','Failed','Refunded'] or not is_seller: raise HTTPException(403,'Seller/admin only')
        o.payment_status=data.payment_status
    o.updated_at=datetime.utcnow(); s.commit(); return order_json(o)
@app.get('/api/admin/overview')
def overview(_:User=Depends(admin),s:Session=Depends(db)):
    orders=s.scalars(select(Order).order_by(Order.created_at.desc())).all(); products=s.scalars(select(Product).order_by(Product.created_at.desc())).all()
    return {'metrics':{'users':s.scalar(select(func.count()).select_from(User)),'products':sum(p.active for p in products),'orders':len(orders),'gross_value':sum(o.amount for o in orders if o.status!='Cancelled'),'potential_fees':sum(o.platform_fee for o in orders if o.status=='Completed')},'orders':[order_json(o) for o in orders],'products':[product_json(p) for p in products if p.active]}

app.mount('/static',StaticFiles(directory=os.path.join(BASE_DIR,'static')),name='static')
@app.get('/')
def root(): return FileResponse(os.path.join(BASE_DIR,'static','index.html'))
