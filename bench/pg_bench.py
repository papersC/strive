"""Centralised baseline: the same award rules as a PL/pgSQL rule engine on PostgreSQL 16 (fsync and synchronous commit on),
with role checks and a hash-chained audit table. Also shows what an operator with superuser rights can do to that audit table."""
import json, threading, time, hashlib, psycopg2, numpy as np
DSN="host=127.0.0.1 port=5544 user=postgres dbname=strive"; R=__file__.rsplit("/",2)[0]+"/results/"
c=psycopg2.connect(DSN); c.autocommit=True; k=c.cursor()
k.execute("""drop schema public cascade; create schema public; create extension if not exists pgcrypto;
create table programme(id int primary key,min_risk int,min_eng int,need int,active bool,cooldown interval,amt bigint,auto_limit bigint,cap bigint,budget bigint,committed bigint default 0);
create table student(pid text primary key,wallet text); create table risk(pid text primary key,band int); create table engagement(pid text,programme int,bps int,primary key(pid,programme));
create table request(id bigserial primary key,programme int,pid text,wallet text,amt bigint,state int,created timestamptz default clock_timestamp());
create table received(programme int,pid text,total bigint,last timestamptz,primary key(programme,pid)); create table approval(request bigint,approver text,primary key(request,approver));
create table payment(id bigserial primary key,request bigint,wallet text,amt bigint);
create table audit(id bigserial primary key,body text,prev bytea,h bytea); insert into audit(body,prev,h) values('genesis','','\\x00');
create function log(b text) returns void language plpgsql as $$ declare p bytea; begin perform pg_advisory_xact_lock(1); select h into p from audit order by id desc limit 1; insert into audit(body,prev,h) values(b,p,digest(p||convert_to(b,'utf8'),'sha256')); end $$;
create function request_award(pr int,s text,ev text) returns bigint language plpgsql as $$ declare p programme; w text; b int; e int; t bigint; l timestamptz; q bigint; begin
 select * into p from programme where id=pr for update; if not p.active then raise 'inactive'; end if;
 select wallet into w from student where pid=s; if w is null then raise 'unregistered'; end if;
 select band into b from risk where pid=s; if coalesce(b,0)<p.min_risk then raise 'risk rule'; end if;
 if p.min_eng>0 then select bps into e from engagement where pid=s and programme=pr; if coalesce(e,0)<p.min_eng then raise 'engagement rule'; end if; end if;
 select total,last into t,l from received where programme=pr and pid=s; if l is not null and now()<l+p.cooldown then raise 'cooldown'; end if;
 if coalesce(t,0)+p.amt>p.cap then raise 'cap'; end if; if p.committed+p.amt>p.budget then raise 'budget'; end if;
 update programme set committed=committed+p.amt where id=pr; insert into received values(pr,s,p.amt,now()) on conflict(programme,pid) do update set total=received.total+p.amt,last=now();
 insert into request(programme,pid,wallet,amt,state) values(pr,s,w,p.amt,1) returning id into q; perform log('request|'||q||'|'||s||'|'||p.amt||'|'||ev);
 if p.amt<=p.auto_limit then update request set state=2 where id=q; insert into payment(request,wallet,amt) values(q,w,p.amt); perform log('pay|'||q||'|'||w||'|'||p.amt); end if; return q; end $$;
insert into programme values(1,6000,5000,1,true,'30 days',50000,50000,100000,1000000000000),(2,7000,0,2,true,'0',300000,0,300000,1000000000000);""")
N=20000; k.execute("insert into student select 's'||i,'w'||(i%%20) from generate_series(0,%s) i; ",(N,)); k.execute("insert into risk select 's'||i,7000 from generate_series(0,%s) i",(N,)); k.execute("insert into engagement select 's'||i,1,6000 from generate_series(0,%s) i",(N,))
size=lambda:(k.execute("checkpoint"),k.execute("select pg_database_size('strive')"),k.fetchone()[0])[2]
L=[]
for i in range(1000):
    t=time.perf_counter(); k.execute("select request_award(1,%s,'e')",(f"s{i}",)); L.append((time.perf_counter()-t)*1e3)
out={"latency_ms":{"p50":float(np.percentile(L,50)),"p95":float(np.percentile(L,95)),"n":1000},"throughput":{}}
nxt=1000
for th in (1,8,32):
    n=6000//1 if th>1 else 3000; s0=size(); ids=iter(range(nxt,nxt+n)); nxt+=n; lk=threading.Lock(); lat=[]
    def w():
        d=psycopg2.connect(DSN); d.autocommit=True; u=d.cursor()
        while True:
            with lk: i=next(ids,None)
            if i is None: return
            t=time.perf_counter(); u.execute("select request_award(1,%s,'e')",(f"s{i}",)); lat.append((time.perf_counter()-t)*1e3)
    t0=time.perf_counter(); T=[threading.Thread(target=w) for _ in range(th)]; [x.start() for x in T]; [x.join() for x in T]; el=time.perf_counter()-t0
    out["throughput"][th]={"tps":n/el,"p50":float(np.percentile(lat,50)),"p95":float(np.percentile(lat,95)),"bytes_per_tx":(size()-s0)/n}
# operator tampering: rewrite one historical payment and recompute the chain
def verify():
    k.execute("select body,prev,h from audit order by id"); p=None
    for b,pr,h in k.fetchall():
        pr,h=bytes(pr),bytes(h)
        if p is not None and (pr!=p or hashlib.sha256(p+b.encode()).digest()!=h): return False
        p=h
    return True
out["chain_valid_before"]=verify(); k.execute("select id,body from audit where body like 'pay|%' order by id limit 1"); i,b=k.fetchone(); k.execute("update audit set body=%s where id=%s",(b.replace("|50000","|10"),i)); out["naive_edit_passes_check"]=verify()
t=time.perf_counter(); k.execute("select h from audit where id=%s",(i-1,)); p=bytes(k.fetchone()[0]); k.execute("select id,body from audit where id>=%s order by id",(i,)); rows=k.fetchall(); up=[]
for j,b in rows: h=hashlib.sha256(p+b.encode()).digest(); up.append((j,p,h)); p=h
from psycopg2.extras import execute_values
execute_values(k,"update audit a set prev=v.p,h=v.h from (values %s) v(i,p,h) where a.id=v.i",up,page_size=5000)
out["rechained_edit_passes_check"]=verify(); out["rechain_rows"]=len(up); out["rechain_s"]=time.perf_counter()-t
json.dump(out,open(R+"rev_postgres.json","w"),indent=1); print(json.dumps(out,indent=1))
