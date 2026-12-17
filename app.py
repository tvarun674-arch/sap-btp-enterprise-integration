import csv, io, json, sqlite3, sys, random, secrets
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit
from html import escape

ROOT = Path(__file__).parent
title, brief, fields, sample = json.loads((ROOT/'case.json').read_text())
token = secrets.token_hex(20)

def connect(path='demo.db'):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript((ROOT/'schema.sql').read_text())
    return db

def save(db, values, key=0):
    if len(values)!=len(fields) or any(type(x)!=int or not 0<=x<=1000000 for x in values):
        raise ValueError('Use whole numbers from 0 through 1000000')
    for name in ('units_per_order','priority','attempt'):
        if name in fields and not values[fields.index(name)]:
            raise ValueError(name+' must be positive')
    with db:
        if key:
            stmt = ','.join(f'{f}=?' for f in fields)
            if not db.execute('update cases set '+stmt+' where id=?',values+[key]).rowcount:
                raise ValueError('Unknown case')
        else:
            key = db.execute('insert into cases values(null,'+','.join('?'*len(values))+')',values).lastrowid
    return key

def seed(db,n):
    rng = random.Random(42)
    def rows():
        for i in range(1,n+1):
            row = [rng.randint(max(1,v//2),max(2,v*2)) for v in sample]
            for j,f in enumerate(fields):
                if f in ('invoice','message_id','legacy_id','tax_key'): row[j]=1000+i
                if f=='priority': row[j]=rng.randint(1,4)
                if f=='http_code': row[j]=rng.choice([200,400,429,503])
                if f=='resolution_minutes' and i%2: row[j]=0
            for a,b in [('debit','credit'),('cash_receipt','bank_deposit'),('source_balance','target_balance'),('ordered','received'),('ordered','billed')]:
                if a in fields and i%3: row[fields.index(b)]=row[fields.index(a)]
            if 'billed' in fields and i%3: row[-1]=row[4]*row[5]
            yield row
    with db:
        db.executemany('insert into cases values(null,'+','.join('?'*len(fields))+')',rows())

def report(db,status=''):
    return db.execute('select * from report where length(?)=0 or status=? order by id desc',(status,status))

class Desk(BaseHTTPRequestHandler):
    def send(self,body,mime='text/html'):
        self.send_response(200)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.end_headers()
        self.wfile.write(body.encode())

    def do_POST(self):
        data=parse_qs(self.rfile.read(min(8192,int(self.headers.get('Content-Length',0)))).decode())
        if data.get('token')!=[token]: return self.send_error(403)
        try:
            save(db,[int(data[f][0]) for f in fields],int(data['key'][0]))
        except (ValueError,KeyError) as e: return self.send_error(400,str(e))
        self.send_response(303)
        self.send_header('Location','/')
        self.end_headers()

    def do_GET(self):
        path,query=urlsplit(self.path).path,parse_qs(urlsplit(self.path).query)
        status=query.get('status',[''])[0]
        cursor=report(db,status)
        headers=[h[0] for h in cursor.description]
        if path=='/export':
            buf=io.StringIO()
            writer=csv.writer(buf)
            writer.writerow(headers)
            writer.writerows(cursor)
            return self.send(buf.getvalue(),'text/csv')
        if path!='/': return self.send_error(404)
        try:
            key=int(query.get('edit',[0])[0])
            page=max(0,int(query.get('page',[0])[0]))
            if key>10**12 or page>10**7: raise ValueError()
        except ValueError: return self.send_error(400)
        row=db.execute('select * from cases where id=?',(key,)).fetchone()
        controls=''.join(f'<label>{f.replace("_"," ")}<br><input type=number min=0 max=1000000 name={f} value={v} required></label>' for f,v in zip(fields,list(row)[1:] if row else sample))
        counts=dict(db.execute('select status,count(*) from report group by status'))
        tabs=''.join(f'<a href="/?status={s}">{s} · {n}</a>' for s,n in counts.items())
        status=escape(status if status in counts else '')
        head=''.join(f'<th>{h.replace("_"," ")}</th>' for h in headers)
        def table(rows,edit=False):
            return ''.join('<tr>'+ (f'<td><a href="/?edit={r[0]}">Edit</a></td>' if edit else '')+''.join('<td>'+escape(str(x if x!=None else '—'))+'</td>' for x in r)+'</tr>' for r in rows)
        import itertools
        body=table(itertools.islice(cursor,page*25,page*25+25),True)
        audit=table(db.execute('select * from changes order by rowid desc limit 6'))
        self.send(f"""<!doctype html><meta name=viewport content="width=device-width, initial-scale=1"><title>{title}</title>
<style>body{{margin:5%;background:#f3f6fa;color:#162c45;font:16px system-ui}}section,form{{background:white;padding:20px;border-radius:12px;overflow:auto;margin:20px 0}}form{{display:flex;flex-wrap:wrap;gap:14px;align-items:end}}input,button,a{{padding:9px;border-radius:6px;border:1px solid #c4d1dc}}a,button{{display:inline-block;margin:3px;text-decoration:none;background:#075e60;color:white;cursor:pointer}}a:hover,button:hover{{background:#163c62}}table{{width:100%;border-collapse:collapse;font-size:14px}}td,th{{white-space:nowrap;text-align:left;padding:9px;border-bottom:1px solid #dae4ec}}th,label,small{{color:#426381;text-transform:uppercase;font-size:12px;letter-spacing:1px}}</style>
<small>SAP process simulation / Local workspace</small><h1>{title}</h1><p>{brief}</p>
<form method=post><input type=hidden name=token value={token}><input type=hidden name=key value={key}>{controls}<button>{'Update #'+str(key) if key else 'Add case'}</button></form>
<a href="/">All · {sum(counts.values())}</a>{tabs}
<section><h3>{status or 'All cases'} · Page {page+1}</h3><table><tr><th></th>{head}</tr>{body}</table></section>
<a href="/?page={max(0,page-1)}&status={status}">Previous</a><a href="/?page={page+1}&status={status}">Next</a><a href="/export?status={status}" download="results.csv">Export CSV</a>
<section><h3>Recent changes</h3><table><tr><th>UTC</th><th>Case</th><th>Action</th><th>Values in form order</th></tr>{audit}</table></section>""")

if __name__=='__main__':
    db=connect()
    if not db.execute('select 1 from cases limit 1').fetchone():
        seed(db,int(sys.argv[1]) if len(sys.argv)>1 else 250)
        save(db,sample)
    server=HTTPServer(("127.0.0.1",8080),Desk)
    print('Open http://127.0.0.1:8080',flush=True)
    server.serve_forever()
